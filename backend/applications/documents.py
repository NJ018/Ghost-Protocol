"""Reading an uploaded invoice or ID (design section 8.1).

read_upload() does everything between "the customer picked a file" and "here are the
pre-filled fields and any problems": check the file, save it under a random name, ask
the AI service to read it, log the call, clean the result and run the upload rules.

If the AI service fails in any way, the file is still saved and the customer gets the
empty form to type the details in (manual entry). Nothing here raises for that.
The customer API (POST /api/applications/{id}/documents) calls this and decides the
application's status.
"""

import logging
import re
import secrets
from dataclasses import dataclass, field

from django.conf import settings

import ai_client
from applications import rules
from applications.models import AILog, Document

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024

# What the AI service may return for each document (ai-service.md). Anything else is dropped.
FIELDS = {
    Document.DocType.INVOICE: ("buyer_name", "make", "model", "variant", "fuel", "engine_cc", "ex_showroom_price",
                               "chassis_no", "engine_no", "invoice_date", "dealer_name"),
    Document.DocType.ID_PROOF: ("full_name", "date_of_birth", "id_last4"),
}
PIPELINES = {
    Document.DocType.INVOICE: AILog.Pipeline.EXTRACT_INVOICE,
    Document.DocType.ID_PROOF: AILog.Pipeline.EXTRACT_ID,
}


class UploadRejected(Exception):
    """The file can't be accepted. The view returns 400 with code and message."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class UploadResult:
    document: Document
    problems: list = field(default_factory=list)  # rules.Problem, all customer-fixable
    manual_entry: bool = False  # the AI service failed: show the empty form


# --- Checking and saving the file ---------------------------------------------------------


def sniff(head: bytes):
    """'jpg', 'png' or 'pdf' from the first bytes of the file. The name and the browser's
    content type are ignored: both are whatever the uploader says they are."""
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"%PDF-"):
        return "pdf"
    return None


def check_upload(uploaded):
    """The file's real type, or UploadRejected."""
    if uploaded.size == 0:
        raise UploadRejected("FILE_EMPTY", "The file is empty.")
    if uploaded.size > MAX_UPLOAD_BYTES:
        raise UploadRejected("FILE_TOO_LARGE", "The file is larger than 5 MB. Please upload a smaller photo or scan.")
    uploaded.seek(0)
    kind = sniff(uploaded.read(8))
    uploaded.seek(0)
    if kind is None:
        raise UploadRejected("FILE_TYPE", "Please upload a JPG, PNG or PDF file.")
    return kind


def save_upload(data: bytes, kind: str) -> str:
    """Save under a random name in UPLOAD_DIR and return that name. The customer's file
    name is never used, so it can't point anywhere else or collide with another file."""
    upload_dir = settings.UPLOAD_DIR
    upload_dir.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(16)}.{kind}"
    with open(upload_dir / name, "xb") as f:  # x: never overwrite
        f.write(data)
    return name


# --- Cleaning what the AI service returned ------------------------------------------------


def cut_id_number(value):
    """Last 4 digits only. The AI service already does this; we don't rely on it."""
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[-4:] or None


def _confidence(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return min(max(number, 0.0), 1.0) if number == number else 0.0


def clean_result(doc_type, result):
    """(fields, confidence) with only the fields this document has, the ID number cut to
    4 digits, and confidence 0 for every empty field."""
    raw_fields = result.get("fields") or {}
    raw_confidence = result.get("confidence") or {}
    fields, confidence = {}, {}
    for name in FIELDS[doc_type]:
        value = raw_fields.get(name)
        if name == "id_last4":
            value = cut_id_number(value)
        fields[name] = value
        confidence[name] = _confidence(raw_confidence.get(name)) if value is not None else 0.0
    return fields, confidence


# --- The whole upload ---------------------------------------------------------------------


def needs_reupload(doc_type, problems):
    """Only a new file can fix a wrong document. Unreadable invoice fields can also be typed
    in on the confirm form (design section 5), so that invoice still counts as read. An ID
    has no such form: its name is what the invoice is compared with."""
    if not problems:
        return False
    if doc_type == Document.DocType.INVOICE:
        return any(p.code != rules.UNREADABLE_FIELD for p in problems)
    return True



def read_upload(application, uploaded, doc_type) -> UploadResult:
    """Check, save and read one upload. Raises UploadRejected for a bad file; never raises
    because of the AI service."""
    kind = check_upload(uploaded)
    data = uploaded.read()
    document = Document.objects.create(
        application=application, doc_type=doc_type, file_path=save_upload(data, kind),
    )
    pipeline = PIPELINES[doc_type]

    try:
        result = ai_client.extract(data, doc_type)
    except ai_client.AIServiceError as exc:
        level = logging.ERROR if exc.kind in ("config", "bad_request") else logging.WARNING
        log.log(level, "Extraction failed for document %s: %s (%s)", document.pk, exc, exc.kind)
        AILog.objects.create(
            application=application, pipeline=pipeline, ok=False,
            output={"error": exc.kind, "status": exc.status},
        )
        document.status = Document.Status.MANUAL_ENTRY
        document.save(update_fields=["status"])
        return UploadResult(document, manual_entry=True)

    fields, confidence = clean_result(doc_type, result)
    returned_type = result.get("doc_type")
    meta = result.get("meta") or {}
    AILog.objects.create(
        application=application,
        pipeline=pipeline,
        model=str(meta.get("model", ""))[:80],
        prompt_version=str(meta.get("prompt_version", ""))[:40],
        latency_ms=meta.get("latency_ms") if isinstance(meta.get("latency_ms"), int) else None,
        ok=True,
        # No values: names, dates and numbers are personal. Which fields came back is enough
        # to measure the model.
        output={
            "doc_type": returned_type,
            "confidence": confidence,
            "empty_fields": [name for name, value in fields.items() if value is None],
            "attempts": meta.get("attempts"),
        },
    )

    problems = rules.run_extraction_checks(
        doc_type, {"doc_type": returned_type, "fields": fields, "confidence": confidence},
    )
    document.extracted = fields
    document.confidence = confidence
    document.problems = [p.as_dict() for p in problems]
    document.status = Document.Status.NEEDS_REUPLOAD if needs_reupload(doc_type, problems) else Document.Status.EXTRACTED
    document.save(update_fields=["extracted", "confidence", "problems", "status"])
    return UploadResult(document, problems=problems)
