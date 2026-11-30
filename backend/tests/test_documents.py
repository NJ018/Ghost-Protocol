"""Uploads: file checks, saving, the AI call and what happens when it fails.
The AI service is replaced by an httpx.MockTransport, so it doesn't need to run."""

import json

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile

import ai_client
from accounts.models import Customer
from applications import documents
from applications.models import AILog, Application, Document

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
PDF = b"%PDF-1.7\n" + b"\x00" * 100

INVOICE_ANSWER = {
    "doc_type": "invoice",
    "fields": {
        "buyer_name": "Rahul Verma", "make": "Velora", "model": "Hatch", "variant": "1.2 VX", "fuel": "petrol",
        "engine_cc": 1197, "ex_showroom_price": 800000, "chassis_no": "MA3EWDE1S00123456",
        "engine_no": "K12NP123456", "invoice_date": "2026-11-20", "dealer_name": "Sunrise Motors",
    },
    "confidence": {name: 0.95 for name in (
        "buyer_name", "make", "model", "variant", "fuel", "engine_cc", "ex_showroom_price",
        "chassis_no", "engine_no", "invoice_date", "dealer_name")},
    "meta": {"model": "qwen/qwen3.8-27b", "prompt_version": "extract_invoice.v1", "latency_ms": 2310, "attempts": 1},
}


@pytest.fixture(autouse=True)
def upload_dir(settings, tmp_path):
    settings.UPLOAD_DIR = tmp_path / "uploads"
    return settings.UPLOAD_DIR


@pytest.fixture
def application(db):
    user = get_user_model().objects.create_user("cust-9876543210")
    customer = Customer.objects.create(user=user, phone="9876543210")
    return Application.objects.create(customer=customer)


@pytest.fixture
def ai_service():
    """Set .respond to (status, body) or to an exception. Records every request."""

    class Fake:
        def __init__(self):
            self.respond = (200, INVOICE_ANSWER)
            self.requests = []

        def handler(self, request):
            self.requests.append(request)
            if isinstance(self.respond, Exception):
                raise self.respond
            status, body = self.respond
            return httpx.Response(status, json=body)

    fake = Fake()
    ai_client.transport = httpx.MockTransport(fake.handler)
    yield fake
    ai_client.transport = None


def upload(data=JPEG, name="invoice.jpg"):
    return SimpleUploadedFile(name, data, content_type="image/jpeg")


# --- File checks ------------------------------------------------------------------------

@pytest.mark.parametrize(("data", "kind"), [(JPEG, "jpg"), (PNG, "png"), (PDF, "pdf")])
def test_accepted_types_by_content(data, kind):
    assert documents.check_upload(upload(data, name="whatever.txt")) == kind


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"MZ\x90\x00 an exe renamed to jpg", "FILE_TYPE"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "FILE_TYPE"),
        (b"", "FILE_EMPTY"),
        (JPEG + b"\x00" * (5 * 1024 * 1024), "FILE_TOO_LARGE"),
    ],
)
def test_rejected_files(application, ai_service, data, code):
    with pytest.raises(documents.UploadRejected) as err:
        documents.read_upload(application, upload(data), "invoice")
    assert err.value.code == code
    assert not Document.objects.exists()
    assert ai_service.requests == []  # never sent to the AI service


def test_exactly_5_mb_is_accepted():
    data = JPEG + b"\x00" * (5 * 1024 * 1024 - len(JPEG))
    assert documents.check_upload(upload(data)) == "jpg"


def test_file_is_saved_under_a_random_name(application, ai_service, upload_dir):
    result = documents.read_upload(application, upload(name="../../etc/passwd.jpg"), "invoice")
    name = result.document.file_path
    assert name.endswith(".jpg") and "passwd" not in name and "/" not in name
    assert (upload_dir / name).read_bytes() == JPEG
    other = documents.read_upload(application, upload(), "invoice").document.file_path
    assert other != name


# --- A successful read ----------------------------------------------------------------------

def test_clean_invoice_is_extracted_and_logged(application, ai_service):
    result = documents.read_upload(application, upload(), "invoice")
    doc = Document.objects.get(pk=result.document.pk)
    assert result.problems == [] and not result.manual_entry
    assert doc.status == Document.Status.EXTRACTED
    assert doc.extracted == INVOICE_ANSWER["fields"]
    assert doc.confidence["chassis_no"] == 0.95

    entry = AILog.objects.get()
    assert entry.pipeline == AILog.Pipeline.EXTRACT_INVOICE and entry.ok
    assert (entry.model, entry.prompt_version, entry.latency_ms) == ("qwen/qwen3.8-27b", "extract_invoice.v1", 2310)
    assert entry.application == application


def test_ai_log_holds_no_personal_details(application, ai_service):
    documents.read_upload(application, upload(), "invoice")
    logged = json.dumps(AILog.objects.get().output)
    for value in ("Rahul", "MA3EWDE1S00123456", "800000", "2026-11-20"):
        assert value not in logged


def test_only_the_file_and_expected_type_are_sent(application, ai_service):
    documents.read_upload(application, upload(), "id_proof")
    request = ai_service.requests[0]
    assert request.url.path == "/extract"
    assert request.headers["X-Service-Token"]
    body = request.content
    assert b'name="expected_type"' in body and b"id_proof" in body
    assert b"9876543210" not in body  # the customer's phone
    assert b"invoice.jpg" not in body  # not even the file name


def test_wrong_document_needs_reupload(application, ai_service):
    ai_service.respond = (200, {"doc_type": "id_proof", "fields": {}, "confidence": {}, "meta": {}})
    result = documents.read_upload(application, upload(), "invoice")
    assert [p.code for p in result.problems] == ["WRONG_DOC_TYPE"]
    assert result.document.status == Document.Status.NEEDS_REUPLOAD


def test_unreadable_field_needs_reupload_or_typing(application, ai_service):
    answer = json.loads(json.dumps(INVOICE_ANSWER))
    answer["fields"]["ex_showroom_price"] = None
    ai_service.respond = (200, answer)
    result = documents.read_upload(application, upload(), "invoice")
    assert [p.code for p in result.problems] == ["UNREADABLE_FIELD"]
    assert result.problems[0].fields == ("ex_showroom_price",)
    assert result.document.confidence["ex_showroom_price"] == 0
    # Still counts as read: the customer can type the price in on the confirm form.
    assert result.document.status == Document.Status.EXTRACTED


def test_unreadable_id_needs_reupload(application, ai_service):
    # An ID has no confirm form: its name is what the invoice is checked against.
    ai_service.respond = (200, {
        "doc_type": "id_proof", "fields": {"full_name": None}, "confidence": {}, "meta": {},
    })
    result = documents.read_upload(application, upload(), "id_proof")
    assert [p.code for p in result.problems] == ["UNREADABLE_FIELD"]
    assert result.document.status == Document.Status.NEEDS_REUPLOAD


def test_full_id_number_is_never_stored(application, ai_service):
    # As if the AI service forgot to cut it
    ai_service.respond = (200, {
        "doc_type": "id_proof",
        "fields": {"full_name": "Rahul Verma", "date_of_birth": "1990-04-12", "id_last4": "5123 4567 4821"},
        "confidence": {"full_name": 0.95, "date_of_birth": 0.9, "id_last4": 0.9},
        "meta": {"model": "mock", "prompt_version": "extract_id.v1", "latency_ms": 5},
    })
    result = documents.read_upload(application, upload(), "id_proof")
    assert Document.objects.get(pk=result.document.pk).extracted["id_last4"] == "4821"
    everything = json.dumps([list(Document.objects.values()), list(AILog.objects.values("output"))], default=str)
    assert "51234567" not in everything and "5123 4567" not in everything


def test_unexpected_fields_are_dropped(application, ai_service):
    answer = json.loads(json.dumps(INVOICE_ANSWER))
    answer["fields"]["premium"] = 0
    ai_service.respond = (200, answer)
    result = documents.read_upload(application, upload(), "invoice")
    assert "premium" not in result.document.extracted


# --- When the AI service fails: manual entry ------------------------------------------------

@pytest.mark.parametrize(
    ("respond", "kind"),
    [
        ((504, {"detail": "The model took too long"}), "timeout"),
        ((502, {"detail": "The model returned unusable output"}), "model_failed"),
        ((401, {"detail": "Missing or wrong service token"}), "config"),
        ((422, {"detail": "bad"}), "bad_request"),
        (httpx.ConnectError("connection refused"), "unreachable"),
        (httpx.ReadTimeout("no answer in 20 seconds"), "unreachable"),
        ((200, {"unexpected": "shape"}), "model_failed"),
    ],
)
def test_ai_failure_leads_to_manual_entry(application, ai_service, upload_dir, respond, kind):
    ai_service.respond = respond
    result = documents.read_upload(application, upload(), "invoice")
    assert result.manual_entry and result.problems == []
    doc = Document.objects.get(pk=result.document.pk)
    assert doc.status == Document.Status.MANUAL_ENTRY
    assert doc.extracted == {}
    assert (upload_dir / doc.file_path).exists()  # kept, for the customer and for ops

    entry = AILog.objects.get()
    assert not entry.ok
    assert entry.output["error"] == kind


@pytest.mark.parametrize(("raw", "cut"), [("123456789012", "9012"), ("4821", "4821"), ("", None), (None, None)])
def test_cut_id_number(raw, cut):
    assert documents.cut_id_number(raw) == cut
