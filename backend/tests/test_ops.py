"""Ops review API (steps.md step 11, docs/auth.md "Tests").

Applications are put into IN_REVIEW directly: the customer submit that normally does it is
step 8.
"""

import datetime as dt
import re

import pytest
from django.contrib.auth.models import Group, User
from django.test import Client
from django.utils import timezone

from accounts.models import AuditEvent, Customer
from applications import policy
from applications.models import Application, Document, Plan, PriceListEntry, Quote, Vehicle
from ops.models import ReviewTask

pytestmark = pytest.mark.django_db

S = Application.Status
JPEG = b"\xff\xd8\xff\xe0" + b"sample image bytes"


@pytest.fixture(autouse=True)
def setup(settings, tmp_path):
    settings.UPLOAD_DIR = tmp_path
    for name in ("customer", "ops_reviewer"):
        Group.objects.get_or_create(name=name)
    PriceListEntry.objects.create(
        make="Velora", model="Hatch", variant="1.2 VX", fuel="petrol", engine_cc=1197, ex_showroom_price=800000,
    )
    Plan.objects.create(code="MG", name="Monsoon Guard", own_damage=True, addons=["ZD", "EP"], deductible=0)


def make_reviewer(username="reviewer"):
    user = User.objects.create_user(username, password="a-long-Passphrase-42")
    user.groups.add(Group.objects.get(name="ops_reviewer"))
    return user


def make_customer(phone="9876543210", name="Rahul Verma"):
    user = User.objects.create_user(f"customer-{phone}")
    user.groups.add(Group.objects.get(name="customer"))
    return Customer.objects.create(user=user, name=name, phone=phone, email="rahul@example.com", city="Delhi", zone="A")


def save_file(settings, name, data=JPEG):
    (settings.UPLOAD_DIR / name).write_bytes(data)
    return name


def make_application(settings, status=S.IN_REVIEW, id_name="Rohan Mehta", flags=("NAME_MISMATCH",), customer=None):
    """An application with an invoice, an ID, a confirmed vehicle, a quote and a review task."""
    application = Application.objects.create(
        customer=customer or make_customer(), status=status, flags=list(flags),
    )
    invoice_fields = {
        "buyer_name": "Rahul Verma", "make": "Velora", "model": "Hatch", "variant": "1.2 VX", "fuel": "petrol",
        "engine_cc": 1197, "ex_showroom_price": 800000, "chassis_no": "MA3EWDE1S00123456",
        "engine_no": "K12NP123456", "invoice_date": "2026-11-20", "dealer_name": "Sunrise Motors",
    }
    Document.objects.create(
        application=application, doc_type="invoice", status="extracted",
        file_path=save_file(settings, f"{application.pk.hex}-inv.jpg"),
        extracted=invoice_fields, confidence={name: 0.95 for name in invoice_fields},
    )
    Document.objects.create(
        application=application, doc_type="id_proof", status="extracted",
        file_path=save_file(settings, f"{application.pk.hex}-id.jpg"),
        extracted={"full_name": id_name, "date_of_birth": "1988-09-03", "id_last4": "3356"},
        confidence={"full_name": 0.95, "date_of_birth": 0.9, "id_last4": 0.9},
    )
    Vehicle.objects.create(
        application=application, make="Velora", model="Hatch", variant="1.2 VX", fuel="petrol", engine_cc=1197,
        ex_showroom_price=800000, chassis_no="MA3EWDE1S00123456", engine_no="K12NP123456",
        invoice_date=timezone.localdate() - dt.timedelta(days=10), dealer_name="Sunrise Motors Pvt Ltd",
        confirmed_by_customer=True,
    )
    quote = Quote.objects.create(application=application, plan_id="MG", idv=760000, total=41335,
                                 breakdown={"net": 35030, "gst": 6305, "total": 41335, "lines": []})
    application.submitted_quote = quote
    application.save(update_fields=["submitted_quote"])
    ReviewTask.objects.create(application=application, reasons=list(flags))
    return application


@pytest.fixture
def reviewer():
    user = make_reviewer()
    client = Client()
    client.force_login(user)
    client.user = user
    return client


def url(application, rest=""):
    return f"/api/ops/applications/{application.pk}{rest}"


def decide(client, application, **body):
    return client.post(url(application, "/decision"), body, content_type="application/json")


# --- Who can get in (docs/auth.md, "Tests") ---------------------------------------------------


def test_customer_calls_the_ops_queue(settings):
    client = Client()
    client.force_login(make_customer().user)
    assert client.get("/api/ops/queue").status_code == 403


def test_customer_cannot_decide(settings):
    application = make_application(settings)
    client = Client()
    client.force_login(application.customer.user)
    assert decide(client, application, decision="approve").status_code == 403
    application.refresh_from_db()
    assert application.status == S.IN_REVIEW


def test_no_session_is_refused():
    assert Client().get("/api/ops/queue").status_code == 403


def test_reviewer_removed_from_group_is_refused_on_next_request(reviewer):
    assert reviewer.get("/api/ops/queue").status_code == 200
    reviewer.user.groups.clear()
    assert reviewer.get("/api/ops/queue").status_code == 403


@pytest.mark.parametrize("status", [S.DOCS_PENDING, S.FLAGGED, S.QUOTED, S.ISSUED, S.REJECTED, S.NEEDS_CUSTOMER_ACTION])
def test_reviewer_opens_an_application_not_in_review(reviewer, settings, status):
    application = make_application(settings, status=status)
    doc = application.documents.first()
    assert reviewer.get(url(application)).status_code == 404
    assert reviewer.get(url(application, f"/documents/{doc.pk}/file")).status_code == 404
    assert decide(reviewer, application, decision="approve").status_code == 404


def test_decision_needs_the_csrf_header(settings):
    application = make_application(settings)
    client = Client(enforce_csrf_checks=True)
    client.force_login(make_reviewer())
    response = decide(client, application, decision="approve")
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


# --- Queue and detail ------------------------------------------------------------------------


def test_queue_lists_only_applications_in_review_longest_waiting_first(reviewer, settings):
    first = make_application(settings, customer=make_customer("9000000001", "First"))
    second = make_application(settings, customer=make_customer("9000000002", "Second"))
    ReviewTask.objects.filter(application=first).update(created_at=timezone.now() - dt.timedelta(hours=2))
    make_application(settings, status=S.ISSUED, customer=make_customer("9000000003", "Done"))

    items = reviewer.get("/api/ops/queue").json()
    assert [item["id"] for item in items] == [str(first.pk), str(second.pk)]
    assert items[0] | {"in_review_since": None} == {
        "id": str(first.pk), "customer_name": "First", "car": "Velora Hatch 1.2 VX",
        "reasons": ["NAME_MISMATCH"], "in_review_since": None, "plan_name": "Monsoon Guard", "total": 41335,
    }


def test_detail_shows_what_each_value_was_compared_against(reviewer, settings):
    application = make_application(settings)
    data = reviewer.get(url(application)).json()

    assert data["flags"] == ["NAME_MISMATCH"]
    assert data["review"]["reasons"] == ["NAME_MISMATCH"]
    assert data["customer"]["name"] == "Rahul Verma"
    assert data["documents"]["invoice"]["file_type"] == "jpg"
    assert data["quote"]["plan_name"] == "Monsoon Guard" and data["quote"]["total"] == 41335

    checks = {c["check"]: c for c in data["checks"]}
    name = checks["Name on invoice and ID"]
    assert (name["value"], name["against"], name["result"], name["code"]) == ("Rahul Verma", "Rohan Mehta", "flag", "NAME_MISMATCH")
    assert name["similarity"] < 0.9
    assert checks["Car is in the price list"]["result"] == "pass"
    assert (checks["Ex-showroom price"]["value"], checks["Ex-showroom price"]["against"]) == (800000, 800000)
    assert checks["Engine size (cc)"]["result"] == "pass"
    assert checks["Invoice date"]["result"] == "pass"


def test_detail_shows_the_ai_reading_next_to_what_the_customer_confirmed(reviewer, settings):
    application = make_application(settings)
    fields = {f["name"]: f for f in reviewer.get(url(application)).json()["invoice_fields"]}
    assert fields["ex_showroom_price"] == {
        "name": "ex_showroom_price", "label": "Ex-showroom price", "read": 800000, "confidence": 0.95,
        "confirmed": 800000, "changed_by_customer": False,
    }
    # The customer typed a longer dealer name than the AI read.
    assert fields["dealer_name"]["changed_by_customer"] is True
    assert fields["dealer_name"]["confirmed"] == "Sunrise Motors Pvt Ltd"


def test_detail_never_shows_more_than_4_id_digits(reviewer, settings):
    application = make_application(settings)
    Document.objects.filter(application=application, doc_type="id_proof").update(
        extracted={"full_name": "Rohan Mehta", "id_last4": "7781 2290 3356"},
    )
    assert reviewer.get(url(application)).json()["id_fields"]["id_last4"] == "3356"


def test_price_and_age_problems_show_both_values(reviewer, settings):
    application = make_application(settings, id_name="Rahul Verma", flags=("PRICE_MISMATCH", "NOT_NEW"))
    Vehicle.objects.filter(application=application).update(
        ex_showroom_price=864000, invoice_date=timezone.localdate() - dt.timedelta(days=45),
    )
    checks = {c["check"]: c for c in reviewer.get(url(application)).json()["checks"]}
    assert checks["Name on invoice and ID"]["result"] == "pass"
    price = checks["Ex-showroom price"]
    assert (price["value"], price["against"], price["code"]) == (864000, 800000, "PRICE_MISMATCH")
    assert checks["Invoice date"]["code"] == "NOT_NEW"
    assert "45 days old" in checks["Invoice date"]["note"]


def test_unread_id_is_marked_for_a_manual_check(reviewer, settings):
    application = make_application(settings, flags=())
    Document.objects.filter(application=application, doc_type="id_proof").update(status="manual_entry", extracted={})
    checks = {c["check"]: c for c in reviewer.get(url(application)).json()["checks"]}
    assert checks["Name on invoice and ID"]["result"] == "not_checked"


def test_document_file_is_streamed_to_the_reviewer(reviewer, settings):
    application = make_application(settings)
    doc = application.documents.get(doc_type="invoice")
    response = reviewer.get(url(application, f"/documents/{doc.pk}/file"))
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert b"".join(response.streaming_content) == JPEG


def test_document_of_another_application_is_404(reviewer, settings):
    application = make_application(settings)
    other = make_application(settings, customer=make_customer("9000000009", "Other"))
    other_doc = other.documents.first()
    assert reviewer.get(url(application, f"/documents/{other_doc.pk}/file")).status_code == 404


# --- Decisions ---------------------------------------------------------------------------------


def test_approve_issues_the_policy_and_records_who_decided(reviewer, settings):
    application = make_application(settings)
    response = decide(reviewer, application, decision="approve")
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["status"] == "ISSUED"
    assert re.fullmatch(r"FC-\d{4}-\d{6}", body["policy_number"])

    application.refresh_from_db()
    assert application.status == S.ISSUED
    assert application.policy_number == body["policy_number"]
    task = ReviewTask.objects.get(application=application)
    assert (task.decision, task.reviewer, task.reviewer_note) == ("approve", reviewer.user, "")
    assert task.decided_at is not None
    assert AuditEvent.objects.filter(action="ops_decision", application=application, user=reviewer.user).exists()
    # Now it's out of review, so the reviewer can't see or decide it again.
    assert reviewer.get(url(application)).status_code == 404
    assert reviewer.get("/api/ops/queue").json() == []


def test_reject_needs_a_note_for_the_customer(reviewer, settings):
    application = make_application(settings)
    response = decide(reviewer, application, decision="reject")
    assert response.status_code == 400
    assert "note" in response.json()

    response = decide(reviewer, application, decision="reject", note="The ID belongs to someone else.")
    assert response.json()["status"] == "REJECTED"
    task = ReviewTask.objects.get(application=application)
    assert task.reviewer_note == "The ID belongs to someone else."


def test_ask_customer_sends_it_back_to_them(reviewer, settings):
    application = make_application(settings)
    response = decide(reviewer, application, decision="ask_customer", note="Please upload your own ID.")
    assert response.json() == {"status": "NEEDS_CUSTOMER_ACTION", "policy_number": None, "decision": "ask_customer"}


@pytest.mark.parametrize("body", [
    {"decision": "approve", "status": "ISSUED"},  # unknown field
    {"decision": "approve_all"},
    {},
    {"decision": "reject", "note": "x" * 1001},
])
def test_bad_decision_bodies_are_refused(reviewer, settings, body):
    application = make_application(settings)
    assert decide(reviewer, application, **body).status_code == 400
    application.refresh_from_db()
    assert application.status == S.IN_REVIEW


def test_decision_without_a_review_task_creates_one(reviewer, settings):
    application = make_application(settings)
    ReviewTask.objects.all().delete()
    assert decide(reviewer, application, decision="approve").status_code == 200
    task = ReviewTask.objects.get(application=application)
    assert task.reasons == ["NAME_MISMATCH"] and task.decision == "approve"


def test_superuser_can_open_any_status_but_only_decide_in_review(settings):
    admin = User.objects.create_superuser("admin", password="a-long-Passphrase-42")
    client = Client()
    client.force_login(admin)
    issued = make_application(settings, status=S.ISSUED)
    assert client.get(url(issued)).status_code == 200
    assert decide(client, issued, decision="reject", note="No").status_code == 409


# --- Issuing a policy ----------------------------------------------------------------------------


def test_issue_policy_draws_again_when_a_number_is_taken(settings, monkeypatch):
    make_application(settings, status=S.ISSUED, customer=make_customer("9000000011", "Taken"))
    Application.objects.filter(status=S.ISSUED).update(policy_number="FC-2026-000001")
    application = make_application(settings, customer=make_customer("9000000012", "New"))
    numbers = iter(["FC-2026-000001", "FC-2026-000002"])
    monkeypatch.setattr(policy, "new_policy_number", lambda: next(numbers))

    assert policy.issue_policy(application) == "FC-2026-000002"
    application.refresh_from_db()
    assert (application.status, application.policy_number) == (S.ISSUED, "FC-2026-000002")
