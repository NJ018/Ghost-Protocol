"""Invoice and ID extraction (design section 8.1, ai-service.md "POST /extract").

1. The upload becomes a JPEG (images.py).
2. The model reads it into a Pydantic schema, one {value, confidence} pair per field.
3. normalise() cleans every answer the same way, live or mock: types, dates, confidence
   from 0 to 1, a null value always has confidence 0, and id_last4 is cut to 4 digits.
4. Unusable output is retried once. Timeouts are not retried: the time is already used up.
"""

import datetime as dt
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from client import ModelOutputError, ModelTimeout, call_with_deadline
from images import to_model_jpeg

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
PROMPT_FILES = {"invoice": "extract_invoice.v1", "id_proof": "extract_id.v1"}

# Retry only if at least this much of the time budget is left. Otherwise the retry
# would almost certainly time out, and Django is waiting.
MIN_SECONDS_FOR_RETRY = 3

DocType = Literal["invoice", "id_proof", "other"]


# --- What the model returns ------------------------------------------------------------
# Every field is required and nullable, with no extra keys: what Groq's strict
# json_schema mode needs. Ranges and formats are checked in normalise(), not here,
# because strict mode doesn't support every JSON Schema keyword.


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextField(_Strict):
    value: str | None = Field(description="Exactly as printed, or null if not readable")
    confidence: float = Field(description="0 to 1")


class InvoiceReading(_Strict):
    doc_type: DocType
    buyer_name: TextField
    make: TextField
    model: TextField
    variant: TextField
    fuel: TextField
    # Numbers are copied as printed and converted in normalise(): the model misread
    # "Rs. 8,00,000.00" as 8000000 when asked for a number, but copies the text exactly.
    engine_cc: TextField = Field(description="As printed, for example '1197 cc'")
    ex_showroom_price: TextField = Field(description="As printed, for example 'Rs. 8,00,000.00'")
    chassis_no: TextField
    engine_no: TextField
    invoice_date: TextField = Field(description="YYYY-MM-DD")
    dealer_name: TextField


class IdReading(_Strict):
    doc_type: DocType
    full_name: TextField
    date_of_birth: TextField = Field(description="YYYY-MM-DD")
    id_last4: TextField = Field(description="Last 4 digits of the ID number only")


SCHEMAS = {"invoice": InvoiceReading, "id_proof": IdReading}
FIELDS = {name: [f for f in schema.model_fields if f != "doc_type"] for name, schema in SCHEMAS.items()}
NUMBER_FIELDS = {"engine_cc", "ex_showroom_price"}
NUMBER_PATTERN = re.compile(r"(?:rs\.?|inr|₹)?\s*(\d[\d,]*)(?:\.\d{1,2})?\s*(?:cc)?", re.IGNORECASE)
DATE_FIELDS = {"invoice_date", "date_of_birth"}


def reading_to_answer(reading: BaseModel) -> dict:
    """A parsed InvoiceReading or IdReading as {doc_type, fields, confidence}."""
    data = reading.model_dump()
    doc_type = data.pop("doc_type")
    return {
        "doc_type": doc_type,
        "fields": {name: pair["value"] for name, pair in data.items()},
        "confidence": {name: pair["confidence"] for name, pair in data.items()},
    }


# --- Cleaning every answer ---------------------------------------------------------------


def _clean_text(value):
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def _clean_number(value):
    """800000, "800000", "8,00,000" and "Rs. 8,00,000.00" all become 800000."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value > 0 and value == int(value) else None
    # Only an optional currency sign, the number (commas allowed) and paise. Anything else,
    # such as "about 1200", is not a number we can trust.
    match = NUMBER_PATTERN.fullmatch(str(value or "").strip())
    if not match:
        return None
    number = int(match.group(1).replace(",", ""))
    return number if number > 0 else None


def _clean_date(value):
    """YYYY-MM-DD, or DD-MM-YYYY / DD/MM/YYYY as printed in India. Anything else is unreadable."""
    text = _clean_text(value)
    if text is None:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def cut_id_number(value):
    """Only the last 4 digits of an ID number, whatever the model returned."""
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[-4:] or None


def _clean_confidence(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:  # NaN
        return 0.0
    return round(min(max(number, 0.0), 1.0), 2)


def normalise(expected_type: str, answer: dict) -> dict:
    """The response body for /extract, minus meta. Raises ModelOutputError if the answer
    isn't even the right shape, which counts as unusable output (so it is retried)."""
    if not isinstance(answer, dict) or answer.get("doc_type") not in ("invoice", "id_proof", "other"):
        raise ModelOutputError("Answer has no valid doc_type")
    raw_fields = answer.get("fields") or {}
    raw_confidence = answer.get("confidence") or {}
    if not isinstance(raw_fields, dict) or not isinstance(raw_confidence, dict):
        raise ModelOutputError("fields and confidence must be objects")

    fields, confidence = {}, {}
    for name in FIELDS[expected_type]:
        value = raw_fields.get(name)
        if name in NUMBER_FIELDS:
            value = _clean_number(value)
        elif name in DATE_FIELDS:
            value = _clean_date(value)
        elif name == "id_last4":
            value = cut_id_number(value)
        elif name == "chassis_no":
            value = re.sub(r"[\s-]", "", str(value)).upper() if value else None
            value = value or None
        elif name == "fuel":
            value = _clean_text(value)
            value = value.lower() if value else None
        else:
            value = _clean_text(value)
        fields[name] = value
        confidence[name] = _clean_confidence(raw_confidence.get(name)) if value is not None else 0.0

    return {"doc_type": answer["doc_type"], "fields": fields, "confidence": confidence}


# --- Running it ----------------------------------------------------------------------


@lru_cache
def load_prompt(expected_type: str) -> tuple[str, str]:
    """(prompt version, prompt text). The version is the file name, such as extract_invoice.v1."""
    version = PROMPT_FILES[expected_type]
    return version, (PROMPTS_DIR / f"{version}.md").read_text(encoding="utf-8")


def read_document(data: bytes, expected_type: str, model, timeout_seconds: float) -> dict:
    """The full /extract response. Raises UnsupportedFile, ModelTimeout or ModelOutputError
    (after one retry), or ModelUnavailable."""
    jpeg = to_model_jpeg(data)
    prompt_version, prompt = load_prompt(expected_type)
    started = time.monotonic()

    attempts = 0
    while True:
        attempts += 1
        remaining = timeout_seconds - (time.monotonic() - started)
        if remaining <= 0:
            raise ModelTimeout("No time left for the model call")
        try:
            answer = call_with_deadline(
                model.read,
                remaining,
                prompt=prompt,
                schema=SCHEMAS[expected_type],
                jpeg=jpeg,
                original=data,
                expected_type=expected_type,
            )
            result = normalise(expected_type, answer)
            break
        except ModelOutputError:
            time_left = timeout_seconds - (time.monotonic() - started)
            if attempts >= 2 or time_left < MIN_SECONDS_FOR_RETRY:
                raise

    result["meta"] = {
        "model": model.name,
        "prompt_version": prompt_version,
        "latency_ms": int((time.monotonic() - started) * 1000),
        "attempts": attempts,
    }
    return result
