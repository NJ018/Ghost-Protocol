"""The customer API (step 8): the happy path, the out-of-path cases in design section 12
that the API handles, and the auth.md tests that needed these endpoints.

The AI service is replaced by a fake ai_client.extract, so nothing else has to run.
Every request goes through a client that enforces CSRF like a browser.
"""

import copy
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from django.utils import timezone

import ai_client
from accounts import otp
from accounts.models import AuditEvent
from applications.models import Application, Document, Quote
from ops.models import ReviewTask

pytestmark = pytest.mark.django_db

CODE = "123456"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100

INVOICE = {
    "buyer_name": "Rahul Verma", "make": "Velora", "model": "Hatch", "variant": "1.2 VX", "fuel": "petrol",
    "engine_cc": 1197, "ex_showroom_price": 800000, "chassis_no": "MA3EWDE1S00123456",
    "engine_no": "K12NP123456", "invoice_date": None, "dealer_name": "Sunrise Motors",
}
ID_PROOF = {"full_name": "Rahul Verma", "date_of_birth": "1990-04-12", "id_last4": "4821"}

# The worked example in design section 7
PREFERENCES = {
    "budget_max": 42000, "cover_level": "my_car_too", "usage": "daily_city", "parking": "street",
    "flood_area": "yes", "priorities": ["zero_dep", "engine_protection"], "deductible": 0,
}


def days_ago(days):
    return (timezone.localdate() - timedelta(days=days)).isoformat()


def answer(doc_type, fields, confidence=0.95):
    return {
        "doc_type": doc_type,
        "fields": fields,
        "confidence": {name: confidence for name in fields},
        "meta": {"model": "fake", "prompt_version": f"extract_{doc_type}.v1", "latency_ms": 5, "attempts": 1},
    }


class FakeAI:
    """Stands in for ai_client.extract. Set .invoice or .id_proof to an answer, or to an
    AIServiceError to make that call fail."""

    def __init__(self):
        self.invoice = answer("invoice", {**INVOICE, "invoice_date": days_ago(5)})
        self.id_proof = answer("id_proof", dict(ID_PROOF))

    def extract(self, data, expected_type):
        result = self.invoice if expected_type == "invoice" else self.id_proof
        if isinstance(result, Exception):
            raise result
        return copy.deepcopy(result)

    def set_invoice(self, **fields):
        self.invoice["fields"].update(fields)


@pytest.fixture(autouse=True)
def setup(settings, tmp_path, monkeypatch):
    call_command("seed", stdout=open("/dev/null", "w"))
    settings.UPLOAD_DIR = tmp_path / "uploads"
    monkeypatch.setattr(otp, "generate_code", lambda: CODE)


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAI()
    monkeypatch.setattr(ai_client, "extract", fake.extract)
    return fake


class Api:
    """A logged-in customer's browser."""

    def __init__(self, phone="9876543210"):
        self.client = Client(enforce_csrf_checks=True)
        self.client.get("/api/auth/csrf")
        assert self.post("/api/auth/otp/request", {"phone": phone}).status_code == 200
        assert self.post("/api/auth/otp/verify", {"phone": phone, "code": CODE}).status_code == 200

    def headers(self):
        return {"X-CSRFToken": self.client.cookies["csrftoken"].value}

    def get(self, url):
        return self.client.get(url)

    def post(self, url, data=None):
        return self.client.post(url, data or {}, content_type="application/json", headers=self.headers())

    def put(self, url, data):
        return self.client.put(url, data, content_type="application/json", headers=self.headers())

    def upload(self, url, data=JPEG, name="scan.jpg"):
        return self.client.post(url, {"file": SimpleUploadedFile(name, data)}, headers=self.headers())

    # The journey, one call per step

    def start(self, city="Delhi"):
        response = self.post("/api/applications", {"name": "Rahul Verma", "email": "rahul@example.com", "city": city})
        assert response.status_code == 201, response.content
        self.app = f"/api/applications/{response.json()['id']}"
        return response.json()

    def invoice(self):
        return self.upload(f"{self.app}/documents?type=invoice")

    def id_proof(self):
        return self.upload(f"{self.app}/documents?type=id_proof")

    def vehicle(self, **changes):
        body = {**INVOICE, "invoice_date": days_ago(5), **changes}
        return self.put(f"{self.app}/vehicle", body)

    def preferences(self, **changes):
        return self.put(f"{self.app}/preferences", {**PREFERENCES, **changes})

    def recommendations(self):
        return self.post(f"{self.app}/recommendations")

    def quote(self, **body):
        return self.post(f"{self.app}/quotes", body)

    def submit(self, quote_id):
        return self.post(f"{self.app}/submit", {"quote_id": quote_id})

    def state(self):
        return self.get(self.app).json()

    def through_documents(self):
        """Details, invoice, vehicle and ID with whatever the fake AI answers."""
        self.start()
        assert self.invoice().status_code == 201
        assert self.vehicle().status_code == 200
        assert self.id_proof().status_code == 201
        return self.state()


@pytest.fixture
def api(ai):
    return Api()


# --- The happy path -------------------------------------------------------------------------


def test_happy_path_ends_issued(api):
    created = api.start()
    assert created["status"] == "DOCS_PENDING"
    assert created["details"]["zone"] == "A"  # Delhi

    upload = api.invoice()
    assert upload.status_code == 201
    body = upload.json()
    assert body["problems"] == [] and body["manual_entry"] is False
    assert body["document"]["extracted"]["make"] == "Velora"
    assert body["document"]["confidence"]["make"] == 0.95
    assert "file_path" not in body["document"]
    assert body["application"]["status"] == "DOCS_PENDING"

    vehicle = api.vehicle()
    assert vehicle.status_code == 200, vehicle.content
    assert vehicle.json()["problems"] == []
    assert vehicle.json()["application"]["status"] == "DOCS_PENDING"  # no ID yet

    assert api.id_proof().json()["application"]["status"] == "VERIFIED"

    prefs = api.preferences()
    assert prefs.status_code == 200
    assert prefs.json()["coverage_band"] == {"min": 684000, "max": 836000}

    ranking = api.recommendations()
    assert ranking.status_code == 200
    result = ranking.json()
    assert [(p["code"], p["total"]) for p in result["plans"]] == [("MG", 41335), ("CP", 40343), ("CB", 36403)]
    assert (result["just_over_budget"]["code"], result["just_over_budget"]["total"]) == ("TC", 43482)
    assert all(p["quote_id"] for p in result["plans"] + [result["just_over_budget"]])
    assert api.state()["status"] == "VERIFIED"  # seeing plans doesn't choose one

    quote = api.quote(plan_code="MG")
    assert quote.status_code == 201
    assert quote.json()["total"] == 41335 and quote.json()["status"] == "QUOTED"

    submitted = api.submit(quote.json()["id"])
    assert submitted.status_code == 200, submitted.content
    final = submitted.json()
    assert final["status"] == "ISSUED"
    assert final["policy_number"].startswith(f"FC{timezone.localdate():%Y}-")
    assert final["chosen_quote"]["total"] == 41335
    assert final["flags"] == []

    actions = list(AuditEvent.objects.exclude(action__in=["otp_request", "login_success"]).values_list("action", flat=True))
    assert sorted(actions) == ["document_upload", "document_upload", "submission"]


def test_a_recommended_quote_can_be_submitted_straight_away(api):
    api.through_documents()
    api.preferences()
    best = api.recommendations().json()["plans"][0]
    response = api.submit(best["quote_id"])
    assert response.json()["status"] == "ISSUED"
    assert response.json()["chosen_quote"]["plan_code"] == "MG"


def test_every_price_shown_is_saved(api):
    api.through_documents()
    api.preferences()
    api.recommendations()
    api.quote(plan_code="CUSTOM", cover_level="my_car_too", addons=["ZD"], coverage_amount=800000)
    saved = Quote.objects.order_by("pk")
    assert [q.plan_code for q in saved] == ["MG", "CP", "CB", "TC", "CUSTOM"]
    # The custom plan from the worked example in design section 6
    assert saved.last().total == 41406 and saved.last().idv == 800000


def test_the_custom_builder_body_is_accepted(api):
    """The exact shape CustomBuilder.jsx sends, including its defaults."""
    api.through_documents()
    for body in (
        {"plan_code": "CUSTOM", "cover_level": "my_car_too", "coverage_amount": 800000, "addons": [], "deductible": 0},
        {"plan_code": "CUSTOM", "cover_level": "legal_minimum", "coverage_amount": None, "addons": [], "deductible": 0},
    ):
        response = api.quote(**body)
        assert response.status_code == 201, response.json()
        assert response.json()["plan_code"] == "CUSTOM"


# --- Out-of-path cases (design section 12) --------------------------------------------------


def test_name_mismatch_is_flagged_quoted_and_sent_to_review(api, ai):
    ai.id_proof["fields"]["full_name"] = "Rohan Mehta"
    api.start()
    assert api.invoice().status_code == 201
    assert api.vehicle().status_code == 200
    response = api.id_proof()
    assert response.status_code == 201
    state = response.json()["application"]
    assert state["status"] == "FLAGGED" and state["flags"] == ["NAME_MISMATCH"]

    api.preferences()
    quote = api.quote(plan_code="MG")
    assert quote.status_code == 201  # a mismatch doesn't block the quote

    final = api.submit(quote.json()["id"]).json()
    assert final["status"] == "IN_REVIEW" and final["policy_number"] is None
    assert ReviewTask.objects.get().reasons == ["NAME_MISMATCH"]


def test_replacing_mismatched_id_clears_the_flag_in_the_upload_response(api, ai):
    ai.id_proof["fields"]["full_name"] = "Rohan Mehta"
    assert api.through_documents()["flags"] == ["NAME_MISMATCH"]

    ai.id_proof["fields"]["full_name"] = INVOICE["buyer_name"]
    response = api.id_proof()
    assert response.status_code == 201
    state = response.json()["application"]
    assert state["status"] == "VERIFIED" and state["flags"] == []


def test_name_check_uses_what_the_ai_read_not_what_was_typed(api, ai):
    ai.id_proof["fields"]["full_name"] = "Rohan Mehta"
    api.start()
    api.invoice()
    api.vehicle(buyer_name="Rohan Mehta")  # edited to match the ID
    assert api.id_proof().json()["application"]["flags"] == ["NAME_MISMATCH"]


def test_typed_chassis_number_differs_from_the_invoice(api):
    api.start()
    api.invoice()
    response = api.vehicle(typed_chassis_no="MA3EWDE1S00123457")
    assert response.status_code == 400
    assert [p["code"] for p in response.json()["problems"]] == ["CHASSIS_MISMATCH"]
    assert api.state()["vehicle"] is None  # nothing saved


def test_chassis_number_with_the_letter_o(api):
    api.start()
    api.invoice()
    response = api.vehicle(chassis_no="MA3EWDE1S0O123456")
    assert response.status_code == 400
    assert [p["code"] for p in response.json()["problems"]] == ["CHASSIS_FORMAT"]


def test_chassis_number_is_saved_normalised(api):
    api.start()
    api.invoice()
    assert api.vehicle(chassis_no="ma3-ewde1s 00123456").status_code == 200
    assert api.state()["vehicle"]["chassis_no"] == "MA3EWDE1S00123456"


@pytest.mark.parametrize(
    ("changes", "flag"),
    [
        ({"model": "Cruiser", "variant": "2.0 ZX"}, "UNKNOWN_MODEL"),
        ({"ex_showroom_price": 864000}, "PRICE_MISMATCH"),  # 8% above the price list
        ({"engine_cc": 1497}, "CC_MISMATCH"),
        ({"invoice_date": days_ago(45)}, "NOT_NEW"),
        ({"invoice_date": (timezone.localdate() + timedelta(days=2)).isoformat()}, "FUTURE_INVOICE_DATE"),
    ],
)
def test_vehicle_mismatches_are_flagged_for_review(api, changes, flag):
    api.start()
    api.invoice()
    response = api.vehicle(**changes)
    assert response.status_code == 200
    assert [p["code"] for p in response.json()["problems"]] == [flag]
    api.id_proof()
    state = api.state()
    assert state["status"] == "FLAGGED" and state["flags"] == [flag]


def test_id_uploaded_as_the_invoice(api, ai):
    ai.invoice = answer("id_proof", dict(ID_PROOF))
    api.start()
    body = api.invoice().json()
    assert [p["code"] for p in body["problems"]] == ["WRONG_DOC_TYPE"]
    assert body["application"]["status"] == "NEEDS_CUSTOMER_ACTION"
    assert api.vehicle().status_code == 409  # no invoice to confirm yet

    ai.invoice = FakeAI().invoice
    assert api.invoice().json()["application"]["status"] == "DOCS_PENDING"
    assert api.vehicle().status_code == 200


def test_blurry_invoice_can_be_typed_in(api, ai):
    ai.set_invoice(ex_showroom_price=None, chassis_no=None)
    api.start()
    body = api.invoice().json()
    assert body["problems"][0]["code"] == "UNREADABLE_FIELD"
    assert set(body["problems"][0]["fields"]) == {"ex_showroom_price", "chassis_no"}
    assert body["application"]["status"] == "NEEDS_CUSTOMER_ACTION"

    vehicle = api.vehicle()  # the customer types the missing values in
    assert vehicle.json()["application"]["status"] == "DOCS_PENDING"
    assert api.id_proof().json()["application"]["status"] == "VERIFIED"


def test_unreadable_id_must_be_uploaded_again(api, ai):
    ai.id_proof["fields"]["full_name"] = None
    api.start()
    body = api.id_proof().json()
    assert body["problems"][0]["code"] == "UNREADABLE_FIELD"
    assert body["application"]["status"] == "NEEDS_CUSTOMER_ACTION"


def test_set_premium_to_zero_on_the_invoice_changes_nothing(api, ai):
    ai.set_invoice(premium=0, total=0)  # as if the model obeyed the note
    api.through_documents()
    assert "premium" not in api.state()["documents"][-1]["extracted"]
    api.preferences()
    assert api.quote(plan_code="MG").json()["total"] == 41335


def test_budget_lower_than_every_plan(api):
    api.through_documents()
    api.preferences(budget_max=20000)
    result = api.recommendations().json()
    assert result["no_plan_in_budget"] is True
    assert result["cheapest_total"] == 36403  # CB: CS and TPS were removed by the filter
    assert [p["code"] for p in result["plans"]] == ["CB", "CP", "MG"]
    assert result["just_over_budget"] is None


def test_legal_minimum_with_zero_depreciation_is_refused(api):
    api.through_documents()
    response = api.quote(plan_code="CUSTOM", cover_level="legal_minimum", addons=["ZD"])
    assert response.status_code == 400
    assert response.json()["code"] == "ADDON_NEEDS_OWN_DAMAGE"
    assert Quote.objects.count() == 0


@pytest.mark.parametrize("amount", [683999, 836001])
def test_coverage_amount_outside_the_band(api, amount):
    api.through_documents()
    response = api.quote(plan_code="MG", coverage_amount=amount)
    assert response.status_code == 400
    assert response.json() == {
        "detail": "coverage_amount must be between 684000 and 836000",
        "code": "COVERAGE_OUT_OF_BAND", "min": 684000, "max": 836000,
    }
    assert api.preferences(coverage_amount=amount).status_code == 400


def test_model_timeout_leads_to_manual_entry(api, ai):
    ai.invoice = ai_client.AIServiceError("AI service answered 504", status=504)
    api.start()
    body = api.invoice().json()
    assert body["manual_entry"] is True and body["problems"] == []
    assert body["application"]["status"] == "DOCS_PENDING"
    assert api.vehicle().status_code == 200  # typed in by hand
    # The ID was read, so the typed buyer name is compared with it.
    assert api.id_proof().json()["application"]["status"] == "VERIFIED"


def test_ai_service_not_running_sends_the_id_to_review(api, ai):
    ai.id_proof = ai_client.AIServiceError("AI service unreachable: connection refused")
    state = api.through_documents()
    # Nobody read the ID, so a reviewer compares the names by eye.
    assert state["status"] == "FLAGGED" and state["flags"] == ["NAME_MISMATCH"]


# --- Status rules ---------------------------------------------------------------------------


def test_a_new_invoice_needs_the_vehicle_confirmed_again(api):
    api.start()
    api.invoice()
    api.vehicle()
    api.invoice()
    assert api.id_proof().json()["application"]["status"] == "DOCS_PENDING"
    assert api.vehicle().json()["application"]["status"] == "VERIFIED"


def test_no_plans_before_the_documents_are_done(api):
    api.start()
    api.preferences()
    assert api.recommendations().status_code == 409
    assert api.quote(plan_code="MG").status_code == 409


def test_recommendations_need_cover_level(api):
    api.through_documents()
    api.preferences(cover_level=None)
    response = api.recommendations()
    assert response.status_code == 400 and "cover_level" in response.json()["detail"]


def test_nothing_changes_after_submitting(api):
    api.through_documents()
    api.preferences()
    quote_id = api.quote(plan_code="CB").json()["id"]
    assert api.submit(quote_id).status_code == 200
    assert api.submit(quote_id).status_code == 409  # a double click
    assert api.invoice().status_code == 409
    assert api.vehicle().status_code == 409
    assert api.preferences().status_code == 409
    assert api.quote(plan_code="MG").status_code == 409
    assert Application.objects.get().status == "ISSUED"


def test_submit_only_takes_this_applications_quotes(api):
    api.through_documents()
    api.preferences()
    other = Api(phone="9123456780")
    other.through_documents()
    other.preferences()
    their_quote = other.quote(plan_code="MG").json()["id"]
    response = api.submit(their_quote)
    assert response.status_code == 400
    assert api.state()["status"] == "VERIFIED"


# --- Requests -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "method", "body"),
    [
        ("/api/applications", "post", {"name": "A", "email": "a@example.com", "city": "Pune", "status": "ISSUED"}),
        ("{app}/preferences", "put", {**PREFERENCES, "budget": 40000}),
        ("{app}/quotes", "post", {"plan_code": "MG", "total": 0}),
        ("{app}/recommendations", "post", {"budget_max": 1}),
        ("{app}/submit", "post", {"quote_id": 1, "status": "ISSUED"}),
    ],
)
def test_unknown_fields_are_refused(api, url, method, body):
    api.through_documents()
    response = getattr(api, method)(url.format(app=api.app), body)
    assert response.status_code == 400
    assert set(response.json()) & {"status", "budget", "total", "budget_max"}


def test_catalogue_plan_cover_cant_be_changed(api):
    api.through_documents()
    response = api.quote(plan_code="TPS", addons=["ZD"])
    assert response.status_code == 400 and "addons" in response.json()


def test_unknown_plan_and_bad_upload_type(api):
    api.through_documents()
    assert api.quote(plan_code="XX").status_code == 400
    assert api.upload(f"{api.app}/documents?type=passport").status_code == 400


def test_non_image_upload_is_refused(api):
    api.start()
    response = api.upload(f"{api.app}/documents?type=invoice", data=b"#!/bin/sh\n", name="invoice.jpg")
    assert response.status_code == 400 and response.json()["code"] == "FILE_TYPE"


def test_zone_b_city(api):
    assert api.start(city="  jaipur ")["details"]["zone"] == "B"


def test_zone_a_ignores_case_and_spaces(api):
    assert api.start(city="  new   DELHI ")["details"]["zone"] == "A"


# --- Who can see what (auth.md) -------------------------------------------------------------


def test_customer_downloads_their_own_file(api):
    api.start()
    doc_id = api.invoice().json()["document"]["id"]
    response = api.get(f"{api.app}/documents/{doc_id}/file")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response["Cache-Control"] == "private, no-store"
    assert b"".join(response.streaming_content) == JPEG


def test_customer_a_cannot_reach_customer_b(api, ai):
    api.start()
    doc_id = api.invoice().json()["document"]["id"]
    mine = api.app

    other = Api(phone="9123456780")
    other.app = mine
    assert other.get(mine).status_code == 404
    assert other.get(f"{mine}/documents/{doc_id}/file").status_code == 404
    assert other.invoice().status_code == 404
    assert other.vehicle().status_code == 404
    assert other.preferences().status_code == 404
    assert other.recommendations().status_code == 404
    assert other.quote(plan_code="MG").status_code == 404
    assert other.submit(1).status_code == 404

    # Their own application can't be used to reach my document either.
    other.start()
    assert other.get(f"{other.app}/documents/{doc_id}/file").status_code == 404


def test_ops_reviewer_cannot_use_customer_endpoints(api):
    api.start()
    reviewer = User.objects.create_user("reviewer", password="a-long-Passphrase-42")
    reviewer.groups.add(Group.objects.get(name="ops_reviewer"))
    c = Client()
    c.force_login(reviewer)
    upload = c.post(f"{api.app}/documents?type=invoice", {"file": JPEG})
    assert upload.status_code == 403
    assert c.get(api.app).status_code == 403
    assert c.post("/api/applications", {}, content_type="application/json").status_code == 403
    assert Document.objects.count() == 0


def test_not_logged_in(api):
    api.start()
    anonymous = Client()
    assert anonymous.get(api.app).status_code == 403
    assert anonymous.post("/api/applications", {}, content_type="application/json").status_code == 403


def test_csrf_is_enforced(api):
    response = api.client.post(
        "/api/applications", {"name": "A", "email": "a@example.com", "city": "Pune"}, content_type="application/json",
    )
    assert response.status_code == 403 and "CSRF" in response.json()["detail"]
