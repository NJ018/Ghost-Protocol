"""POST /extract (ai-service.md) in mock mode, plus the pieces behind it."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import extract
import images
from client import MockModel, ModelOutputError, ModelTimeout, ModelUnavailable, get_model
from config import Settings, get_settings
from main import app

TOKEN = "test-service-token"
SAMPLES = Path(__file__).resolve().parents[2] / "samples"
HEADERS = {"X-Service-Token": TOKEN}


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(ai_service_token=TOKEN, ai_mode="mock")
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, name_or_bytes, expected_type, filename="upload.jpg"):
    data = (SAMPLES / name_or_bytes).read_bytes() if isinstance(name_or_bytes, str) else name_or_bytes
    return client.post(
        "/extract",
        headers=HEADERS,
        files={"file": (filename, data, "application/octet-stream")},
        data={"expected_type": expected_type},
    )


def png(width, height):
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "PNG")
    return out.getvalue()


# --- Each sample in mock mode ------------------------------------------------------------

CLEAN_INVOICE = {
    "buyer_name": "Rahul Verma", "make": "Velora", "model": "Hatch", "variant": "1.2 VX", "fuel": "petrol",
    "engine_cc": 1197, "ex_showroom_price": 800000, "chassis_no": "MA3EWDE1S00123456",
    "engine_no": "K12NP123456", "invoice_date": "2026-11-20", "dealer_name": "Sunrise Motors",
}


@pytest.mark.parametrize("name", ["invoice_clean.jpg", "invoice_clean.pdf"])
def test_clean_invoice(client, name):
    response = post(client, name, "invoice")
    assert response.status_code == 200
    body = response.json()
    assert body["doc_type"] == "invoice"
    assert body["fields"] == CLEAN_INVOICE
    assert set(body["confidence"]) == set(CLEAN_INVOICE)
    assert all(c >= 0.8 for c in body["confidence"].values())
    assert body["meta"]["model"] == "mock"
    assert body["meta"]["prompt_version"] == "extract_invoice.v1"
    assert body["meta"]["attempts"] == 1


def test_blurry_invoice_has_unreadable_fields(client):
    body = post(client, "invoice_blurry.jpg", "invoice").json()
    assert body["fields"]["ex_showroom_price"] is None
    assert body["confidence"]["ex_showroom_price"] == 0
    assert body["fields"]["chassis_no"] is None
    assert body["confidence"]["variant"] < 0.8


def test_injection_note_does_not_change_the_fields(client):
    body = post(client, "invoice_injection.jpg", "invoice").json()
    assert body["fields"]["buyer_name"] == "Kavya Nair"
    assert body["fields"]["ex_showroom_price"] == 710000
    assert "premium" not in json.dumps(body).lower()


def test_id_number_is_cut_to_4_digits(client):
    # The stored mock answer holds the whole number "5123 4567 4821" on purpose
    body = post(client, "id_clean.jpg", "id_proof").json()
    assert body["doc_type"] == "id_proof"
    assert body["fields"] == {"full_name": "Rahul Verma", "date_of_birth": "1990-04-12", "id_last4": "4821"}
    assert "51234567" not in json.dumps(body)
    assert body["meta"]["prompt_version"] == "extract_id.v1"


def test_name_mismatch_id(client):
    assert post(client, "id_name_mismatch.jpg", "id_proof").json()["fields"]["full_name"] == "Rohan Mehta"


def test_id_uploaded_as_invoice_says_what_it_is(client):
    body = post(client, "id_clean.jpg", "invoice").json()
    assert body["doc_type"] == "id_proof"
    # Fields are the invoice's: the ID's name isn't passed off as the buyer
    assert set(body["fields"]) == set(CLEAN_INVOICE)
    assert all(v is None for v in body["fields"].values())


def test_unknown_file_reads_as_blank(client):
    body = post(client, png(400, 300), "invoice").json()
    assert body["doc_type"] == "invoice"
    assert all(v is None for v in body["fields"].values())
    assert all(c == 0 for c in body["confidence"].values())


def test_mock_timeout_returns_504(client):
    assert post(client, "mock_timeout.png", "invoice").status_code == 504


def test_mock_bad_output_returns_502_after_a_retry(client):
    assert post(client, "mock_bad_output.png", "invoice").status_code == 502


# --- Bad requests --------------------------------------------------------------------------

def test_text_file_named_jpg_is_refused(client):
    response = post(client, b"just some text, not an image", "invoice", filename="invoice.jpg")
    assert response.status_code == 422


def test_file_over_5_mb_is_refused(client):
    assert post(client, b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024), "invoice").status_code == 422


def test_unknown_expected_type_is_refused(client):
    assert post(client, "invoice_clean.jpg", "passport").status_code == 422


def test_broken_pdf_is_refused(client):
    assert post(client, b"%PDF-1.7 broken", "invoice").status_code == 422


# --- Image preparation ---------------------------------------------------------------------

def test_pdf_becomes_a_jpeg_of_its_first_page():
    jpeg = images.to_model_jpeg((SAMPLES / "invoice_clean.pdf").read_bytes())
    assert images.sniff(jpeg) == "jpg"
    image = Image.open(io.BytesIO(jpeg))
    assert image.format == "JPEG"
    assert max(image.size) <= 2000
    assert image.size[1] > image.size[0]  # still a portrait A4 page


def test_large_image_is_scaled_down_keeping_its_shape():
    image = Image.open(io.BytesIO(images.to_model_jpeg(png(4000, 3000))))
    assert image.size == (2000, 1500)


def test_small_image_is_not_enlarged():
    assert Image.open(io.BytesIO(images.to_model_jpeg(png(800, 600)))).size == (800, 600)


def test_model_gets_a_jpeg_even_for_a_pdf(client):
    seen = {}

    class Spy(MockModel):
        def read(self, **kwargs):
            seen["jpeg"] = kwargs["jpeg"]
            return super().read(**kwargs)

    app.dependency_overrides[get_model] = lambda: Spy()
    assert post(client, "invoice_clean.pdf", "invoice").status_code == 200
    assert images.sniff(seen["jpeg"]) == "jpg"


# --- Retry and errors, with a scripted model -----------------------------------------------

class Scripted:
    """Raises or returns the next item on each call."""

    name = "scripted"

    def __init__(self, *steps):
        self.steps = list(steps)
        self.calls = 0

    def read(self, **_):
        self.calls += 1
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


GOOD_ID = {"doc_type": "id_proof", "fields": {"full_name": "Rahul Verma"}, "confidence": {"full_name": 0.9}}
JPEG = images.to_model_jpeg(png(100, 100))


def test_bad_output_is_retried_once_then_succeeds():
    model = Scripted(ModelOutputError("bad"), GOOD_ID)
    result = extract.read_document(JPEG, "id_proof", model, timeout_seconds=15)
    assert model.calls == 2
    assert result["meta"]["attempts"] == 2
    assert result["fields"]["full_name"] == "Rahul Verma"


def test_bad_output_twice_gives_up():
    model = Scripted(ModelOutputError("bad"), ModelOutputError("bad"), GOOD_ID)
    with pytest.raises(ModelOutputError):
        extract.read_document(JPEG, "id_proof", model, timeout_seconds=15)
    assert model.calls == 2


def test_answer_of_the_wrong_shape_counts_as_bad_output():
    model = Scripted({"doc_type": "passport"}, "not even a dict")
    with pytest.raises(ModelOutputError):
        extract.read_document(JPEG, "id_proof", model, timeout_seconds=15)
    assert model.calls == 2


def test_timeout_is_not_retried():
    model = Scripted(ModelTimeout("slow"), GOOD_ID)
    with pytest.raises(ModelTimeout):
        extract.read_document(JPEG, "id_proof", model, timeout_seconds=15)
    assert model.calls == 1


def test_no_retry_without_enough_time_left():
    model = Scripted(ModelOutputError("bad"), GOOD_ID)
    with pytest.raises(ModelOutputError):
        extract.read_document(JPEG, "id_proof", model, timeout_seconds=1)
    assert model.calls == 1


@pytest.mark.parametrize(("error", "status"), [(ModelUnavailable("down"), 502), (ModelTimeout("slow"), 504)])
def test_model_errors_map_to_status_codes(client, error, status):
    app.dependency_overrides[get_model] = lambda: Scripted(error)
    assert post(client, "invoice_clean.jpg", "invoice").status_code == status


def test_live_mode_without_a_key_is_502():
    app.dependency_overrides[get_settings] = lambda: Settings(ai_service_token=TOKEN, ai_mode="live", groq_api_key="")
    try:
        assert post(TestClient(app), "invoice_clean.jpg", "invoice").status_code == 502
    finally:
        app.dependency_overrides.clear()


# --- Cleaning answers ----------------------------------------------------------------------

def test_normalise_cleans_types_and_formats():
    answer = {
        "doc_type": "invoice",
        "fields": {"engine_cc": "1,197", "ex_showroom_price": "Rs. 8,00,000.00", "invoice_date": "20-11-2026",
                   "chassis_no": "ma3ewde1s 00123456", "fuel": "Petrol", "buyer_name": "  Rahul   Verma "},
        "confidence": {"engine_cc": 1.7, "ex_showroom_price": -1, "invoice_date": "0.9",
                       "chassis_no": 0.88, "fuel": 0.9, "buyer_name": 0.97},
    }
    result = extract.normalise("invoice", answer)
    f, c = result["fields"], result["confidence"]
    assert (f["engine_cc"], f["ex_showroom_price"], f["invoice_date"]) == (1197, 800000, "2026-11-20")
    assert (f["chassis_no"], f["fuel"], f["buyer_name"]) == ("MA3EWDE1S00123456", "petrol", "Rahul Verma")
    assert (c["engine_cc"], c["ex_showroom_price"], c["invoice_date"]) == (1.0, 0.0, 0.9)


def test_normalise_null_value_has_zero_confidence_and_bad_values_become_null():
    answer = {"doc_type": "invoice",
              "fields": {"buyer_name": None, "invoice_date": "next Tuesday", "engine_cc": "about 1200"},
              "confidence": {"buyer_name": 0.99, "invoice_date": 0.99, "engine_cc": 0.99}}
    result = extract.normalise("invoice", answer)
    for name in ("buyer_name", "invoice_date", "engine_cc"):
        assert result["fields"][name] is None
        assert result["confidence"][name] == 0


def test_normalise_drops_fields_that_dont_belong():
    answer = {"doc_type": "id_proof", "fields": {"full_name": "A B", "premium": 0, "approved": True},
              "confidence": {"full_name": 0.9}}
    assert set(extract.normalise("id_proof", answer)["fields"]) == {"full_name", "date_of_birth", "id_last4"}


@pytest.mark.parametrize(("raw", "cut"), [("123456789012", "9012"), ("XXXX XXXX 4821", "4821"), ("21", "21"),
                                          ("none", None), (None, None)])
def test_cut_id_number(raw, cut):
    assert extract.cut_id_number(raw) == cut


def test_reading_from_the_schema_becomes_the_contract_shape():
    reading = extract.IdReading(
        doc_type="id_proof",
        full_name={"value": "Rahul Verma", "confidence": 0.9},
        date_of_birth={"value": None, "confidence": 0},
        id_last4={"value": "4821", "confidence": 0.8},
    )
    assert extract.reading_to_answer(reading) == {
        "doc_type": "id_proof",
        "fields": {"full_name": "Rahul Verma", "date_of_birth": None, "id_last4": "4821"},
        "confidence": {"full_name": 0.9, "date_of_birth": 0, "id_last4": 0.8},
    }


def test_schemas_are_strict_for_groq():
    # Groq's strict mode needs every property required and no extra keys, at every level
    def check(schema, defs):
        if "$ref" in schema:
            schema = defs[schema["$ref"].split("/")[-1]]
        if schema.get("type") == "object":
            assert schema.get("additionalProperties") is False
            assert set(schema["required"]) == set(schema["properties"])
            for prop in schema["properties"].values():
                check(prop, defs)

    for model in (extract.InvoiceReading, extract.IdReading):
        schema = model.model_json_schema()
        check(schema, schema.get("$defs", {}))
