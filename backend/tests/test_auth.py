"""Login, sessions and permissions (docs/auth.md, "Tests")."""

import logging
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.contrib.sessions.models import Session
from django.test import Client
from django.urls import path
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts import otp
from config import urls as config_urls
from accounts.models import AuditEvent, Customer, PhoneOTP
from accounts.permissions import IsCustomer, IsOpsReviewer

pytestmark = pytest.mark.django_db

PHONE = "9876543210"
CODE = "123456"


# A throwaway endpoint for each role, so the permission classes can be tested
# before the real customer and ops endpoints exist (steps 8 and 11).
@api_view(["GET"])
@permission_classes([IsCustomer])
def customer_only(request):
    return Response({"ok": True})


@api_view(["GET"])
@permission_classes([IsOpsReviewer])
def ops_only(request):
    return Response({"ok": True})


urlpatterns = config_urls.urlpatterns + [
    path("test/customer-only", customer_only),
    path("test/ops-only", ops_only),
]
role_urls = pytest.mark.urls(__name__)


@pytest.fixture(autouse=True)
def groups():
    for name in ("customer", "ops_reviewer"):
        Group.objects.get_or_create(name=name)


@pytest.fixture(autouse=True)
def fixed_code(monkeypatch):
    monkeypatch.setattr(otp, "generate_code", lambda: CODE)


@pytest.fixture
def client():
    return csrf_client()


def csrf_client():
    """A client that enforces CSRF like a browser, with the csrftoken cookie already set."""
    c = Client(enforce_csrf_checks=True)
    c.get("/api/auth/csrf")
    return c


def post(c, url, data=None, csrf=True):
    headers = {"X-CSRFToken": c.cookies["csrftoken"].value} if csrf else {}
    return c.post(url, data or {}, content_type="application/json", headers=headers)


def customer_login(c, phone=PHONE):
    assert post(c, "/api/auth/otp/request", {"phone": phone}).status_code == 200
    response = post(c, "/api/auth/otp/verify", {"phone": phone, "code": CODE})
    assert response.status_code == 200, response.content
    return response


def make_ops(username="reviewer", password="a-long-Passphrase-42"):
    user = User.objects.create_user(username, password=password)
    user.groups.add(Group.objects.get(name="ops_reviewer"))
    return user


# --- Customer OTP ---------------------------------------------------------


def test_otp_login_creates_customer_in_group(client):
    response = customer_login(client)
    assert response.json() == {"id": response.json()["id"], "role": "customer", "phone": PHONE}
    user = User.objects.get(username=f"cust_{PHONE}")
    assert user.groups.filter(name="customer").exists()
    assert not user.has_usable_password()
    assert Customer.objects.get(user=user).phone == PHONE
    assert client.get("/api/auth/me").json()["role"] == "customer"


def test_second_login_reuses_the_account(client):
    customer_login(client)
    customer_login(csrf_client())
    assert User.objects.filter(username=f"cust_{PHONE}").count() == 1


def test_phone_is_normalised(client):
    customer_login(client, phone="+91 98765-43210")
    assert User.objects.filter(username=f"cust_{PHONE}").exists()


def test_unknown_fields_are_refused(client):
    response = post(client, "/api/auth/otp/request", {"phone": PHONE, "role": "ops_reviewer"})
    assert response.status_code == 400
    assert response.json() == {"role": ["Unknown field."]}


def test_invalid_phone_is_refused(client):
    assert post(client, "/api/auth/otp/request", {"phone": "12345"}).status_code == 400


def test_only_the_hash_is_stored(client):
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    stored = PhoneOTP.objects.get(phone=PHONE)
    assert CODE not in stored.code_hash
    assert abs(stored.expires_at - stored.created_at - timedelta(minutes=5)) < timedelta(seconds=1)


def test_demo_mode_prints_the_code(client, caplog, settings):
    settings.OTP_DEMO_MODE = True
    with caplog.at_level(logging.INFO, logger="accounts"):
        post(client, "/api/auth/otp/request", {"phone": PHONE})
    assert CODE in caplog.text


def test_code_is_not_logged_outside_demo_mode(client, caplog, settings):
    settings.OTP_DEMO_MODE = False
    with caplog.at_level(logging.INFO, logger="accounts"):
        post(client, "/api/auth/otp/request", {"phone": PHONE})
    assert CODE not in caplog.text


def test_used_code_cannot_be_used_again(client):
    customer_login(client)
    response = post(csrf_client(), "/api/auth/otp/verify", {"phone": PHONE, "code": CODE})
    assert response.status_code == 400


def test_expired_code_is_refused(client):
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    PhoneOTP.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": CODE}).status_code == 400


def test_five_wrong_codes_cancel_the_otp(client):
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    for _ in range(5):
        assert post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": "000000"}).status_code == 400
    assert post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": CODE}).status_code == 400
    assert PhoneOTP.objects.get(phone=PHONE).cancelled


def test_new_code_replaces_the_old_one(client, monkeypatch):
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    monkeypatch.setattr(otp, "generate_code", lambda: "654321")
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    assert post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": CODE}).status_code == 400
    assert post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": "654321"}).status_code == 200


def test_fourth_otp_request_in_15_minutes_is_refused(client):
    for _ in range(3):
        assert post(client, "/api/auth/otp/request", {"phone": PHONE}).status_code == 200
    assert post(client, "/api/auth/otp/request", {"phone": PHONE}).status_code == 429
    # Another number is not affected.
    assert post(client, "/api/auth/otp/request", {"phone": "9123456780"}).status_code == 200


def test_otp_requests_allowed_again_after_15_minutes(client):
    for _ in range(3):
        post(client, "/api/auth/otp/request", {"phone": PHONE})
    PhoneOTP.objects.update(created_at=timezone.now() - timedelta(minutes=16))
    assert post(client, "/api/auth/otp/request", {"phone": PHONE}).status_code == 200


# --- CSRF -----------------------------------------------------------------


def test_otp_verify_without_csrf_token_is_refused(client):
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    response = post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": CODE}, csrf=False)
    assert response.status_code == 403
    assert "CSRF Failed" in response.json()["detail"]


def test_otp_request_without_csrf_token_is_refused(client):
    assert post(client, "/api/auth/otp/request", {"phone": PHONE}, csrf=False).status_code == 403


def test_logged_in_post_without_csrf_token_is_refused(client):
    customer_login(client)
    response = post(client, "/api/auth/logout", csrf=False)
    assert response.status_code == 403
    assert "CSRF Failed" in response.json()["detail"]


def test_csrf_token_changes_at_login(client):
    before = client.cookies["csrftoken"].value
    customer_login(client)
    assert client.cookies["csrftoken"].value != before


# --- Sessions -------------------------------------------------------------


def test_no_session_on_protected_endpoint_is_refused():
    c = Client()
    assert c.get("/api/auth/me").status_code == 403
    assert c.get("/api/plans").status_code == 403


def test_session_id_changes_at_login(client):
    client.session  # the test client creates an anonymous session and its cookie
    before = client.cookies["sessionid"].value
    customer_login(client)
    assert client.cookies["sessionid"].value != before


def test_old_session_cookie_is_useless_after_logout(client):
    customer_login(client)
    old = client.cookies["sessionid"].value
    assert post(client, "/api/auth/logout").status_code == 200
    assert not Session.objects.filter(session_key=old).exists()

    replay = Client()
    replay.cookies["sessionid"] = old
    assert replay.get("/api/auth/me").status_code == 403


@pytest.fixture
def minutes_later(monkeypatch):
    """minutes_later(n) moves the clock to n minutes after the test started."""
    real_now = timezone.now

    def move(minutes):
        monkeypatch.setattr(timezone, "now", lambda: real_now() + timedelta(minutes=minutes))

    return move


def test_customer_session_ends_after_30_idle_minutes(client, minutes_later):
    customer_login(client)
    assert client.session.get_expiry_age() == 30 * 60
    minutes_later(31)
    assert client.get("/api/auth/me").status_code == 403


def test_customer_activity_keeps_the_session_alive(client, minutes_later):
    customer_login(client)
    minutes_later(29)
    assert client.get("/api/auth/me").status_code == 200
    minutes_later(29 + 29)
    assert client.get("/api/auth/me").status_code == 200


def test_ops_session_lasts_60_idle_minutes(client, minutes_later):
    make_ops()
    assert post(client, "/api/auth/login", {"username": "reviewer", "password": "a-long-Passphrase-42"}).status_code == 200
    assert client.session.get_expiry_age() == 60 * 60
    minutes_later(59)
    assert client.get("/api/auth/me").status_code == 200
    minutes_later(59 + 61)
    assert client.get("/api/auth/me").status_code == 403


# --- Ops login and lockout ------------------------------------------------


def test_ops_login(client):
    make_ops()
    response = post(client, "/api/auth/login", {"username": "reviewer", "password": "a-long-Passphrase-42"})
    assert response.status_code == 200
    assert response.json()["role"] == "ops_reviewer"


def test_customer_cannot_use_ops_login(client):
    customer_login(client)
    response = post(csrf_client(), "/api/auth/login", {"username": f"cust_{PHONE}", "password": "anything"})
    assert response.status_code == 400


def test_user_without_a_role_cannot_use_ops_login(client):
    User.objects.create_user("plain", password="a-long-Passphrase-42")
    response = post(client, "/api/auth/login", {"username": "plain", "password": "a-long-Passphrase-42"})
    assert response.status_code == 400
    assert client.get("/api/auth/me").status_code == 403


def test_sixth_wrong_ops_password_is_locked_out(client):
    make_ops()
    statuses = [
        post(client, "/api/auth/login", {"username": "reviewer", "password": "wrong"}).status_code for _ in range(5)
    ]
    assert statuses[:4] == [400] * 4
    # Locked now: even the right password is refused.
    response = post(client, "/api/auth/login", {"username": "reviewer", "password": "a-long-Passphrase-42"})
    assert response.status_code == 429
    assert "Too many failed logins" in response.json()["detail"]


def test_wrong_otps_do_not_trigger_the_ops_lockout(client):
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    for _ in range(5):
        post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": "000000"})
    make_ops()
    response = post(client, "/api/auth/login", {"username": "reviewer", "password": "a-long-Passphrase-42"})
    assert response.status_code == 200


def test_ops_lockout_does_not_block_otp_login(client):
    make_ops()
    for _ in range(6):
        post(client, "/api/auth/login", {"username": "reviewer", "password": "wrong"})
    customer_login(client)


# --- Roles ----------------------------------------------------------------


@role_urls
def test_customer_cannot_call_ops_endpoint(client):
    customer_login(client)
    assert client.get("/test/customer-only").status_code == 200
    assert client.get("/test/ops-only").status_code == 403


@role_urls
def test_ops_reviewer_cannot_call_customer_endpoint():
    c = Client()
    c.force_login(make_ops())
    assert c.get("/test/ops-only").status_code == 200
    assert c.get("/test/customer-only").status_code == 403


@role_urls
def test_superuser_counts_as_ops_reviewer():
    c = Client()
    c.force_login(User.objects.create_superuser("admin", password="a-long-Passphrase-42"))
    assert c.get("/test/ops-only").status_code == 200


@role_urls
def test_removed_reviewer_is_refused_on_next_request():
    reviewer = make_ops()
    c = Client()
    c.force_login(reviewer)
    assert c.get("/test/ops-only").status_code == 200
    reviewer.groups.clear()
    assert c.get("/test/ops-only").status_code == 403


# --- Audit log ------------------------------------------------------------


def test_audit_events_for_otp_login_and_logout(client):
    customer_login(client)
    post(client, "/api/auth/logout")
    user = User.objects.get(username=f"cust_{PHONE}")
    actions = list(AuditEvent.objects.order_by("created_at", "id").values_list("action", "user"))
    assert actions == [("otp_request", None), ("login_success", user.pk), ("logout", user.pk)]
    assert all(e.ip_address == "127.0.0.1" for e in AuditEvent.objects.all())


def test_audit_events_for_failed_logins(client):
    post(client, "/api/auth/otp/request", {"phone": PHONE})
    post(client, "/api/auth/otp/verify", {"phone": PHONE, "code": "000000"})
    post(client, "/api/auth/login", {"username": "nobody", "password": "wrong"})
    assert AuditEvent.objects.filter(action="login_failure").count() == 2
