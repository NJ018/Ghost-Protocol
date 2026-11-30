"""POST and GET /api/applications/{id}/chat, with the AI service replaced by a fake."""

import json

import httpx
import pytest
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client

import ai_client
from accounts.models import Customer
from applications.chat import OFFLINE_REPLY
from applications.models import AILog, Application, ChatMessage, Preferences, Quote, Vehicle
from insurance_core.recommend import recommend

pytestmark = pytest.mark.django_db

CAR = {"engine_cc": 1197, "ex_showroom_price": 800000}
KEYS_UPDATE = {"budget_max": 42000, "cover_level": "my_car_too", "usage": "daily_city", "flood_area": "yes",
               "priorities": ["zero_dep"]}
GOOD_REPLY = ("I've noted your budget of ₹42,000. Monsoon Guard fits best. "
              "Total Care covers more but is ₹1,482 over your budget.")


def ai_answer(keys_update=KEYS_UPDATE, reply=GOOD_REPLY, stored=None, **overrides):
    """What a correct AI service would answer, priced with the same insurance_core."""
    result = recommend({**(stored or {}), **keys_update}, CAR, "A")
    plans = [{"code": p["code"], "total": p["total"], "reasons": [r["code"] for r in p["reasons"]],
              "just_over_budget": False, "over_budget_by": p["over_budget_by"]} for p in result["plans"]]
    jo = result["just_over_budget"]
    plans.append({"code": jo["code"], "total": jo["total"], "reasons": [], "just_over_budget": True,
                  "over_budget_by": jo["over_budget_by"]})
    return {"intent": "recommend", "keys_update": keys_update, "reply": reply, "plans": plans, "sources": [],
            "guard": {"passed": True, "fallback_used": False},
            "meta": {"model": "qwen/qwen3.8-27b", "prompt_version": "understand_ask.v1+explain_plans.v1",
                     "latency_ms": 3120}, **overrides}


@pytest.fixture(autouse=True)
def seeded():
    call_command("seed", verbosity=0)


@pytest.fixture
def customer_user():
    user = User.objects.create_user("cust-9876543210")
    user.groups.add(Group.objects.get(name="customer"))
    Customer.objects.create(user=user, phone="9876543210", name="Rahul Verma", email="rahul@example.com",
                            city="Delhi", zone="A")
    return user


@pytest.fixture
def application(customer_user):
    app = Application.objects.create(customer=customer_user.customer, status=Application.Status.VERIFIED)
    Vehicle.objects.create(application=app, make="Velora", model="Hatch", variant="1.2 VX", fuel="petrol",
                           engine_cc=1197, ex_showroom_price=800000, chassis_no="MA3EWDE1S00123456",
                           confirmed_by_customer=True)
    return app


@pytest.fixture
def client(customer_user):
    c = Client()
    c.force_login(customer_user)
    return c


@pytest.fixture
def ai():
    class Fake:
        def __init__(self):
            self.respond = (200, ai_answer())
            self.requests = []

        def handler(self, request):
            self.requests.append(json.loads(request.content))
            if isinstance(self.respond, Exception):
                raise self.respond
            status, body = self.respond
            return httpx.Response(status, json=body)

    fake = Fake()
    ai_client.transport = httpx.MockTransport(fake.handler)
    yield fake
    ai_client.transport = None


def chat(client, application, message="I drive to office daily, budget 42k, want zero dep"):
    return client.post(f"/api/applications/{application.pk}/chat", {"message": message},
                       content_type="application/json")


# --- The happy path --------------------------------------------------------------------------

def test_reply_keys_and_plans(client, application, ai):
    response = chat(client, application)
    assert response.status_code == 200
    body = response.json()
    assert body["offline"] is False
    assert body["reply"] == GOOD_REPLY
    assert body["keys"] == KEYS_UPDATE
    assert body["changed_keys"] == sorted(KEYS_UPDATE)
    assert [p["code"] for p in body["plans"]] == ["MG", "CP", "CS", "TC"]
    assert body["plans"][0]["total"] == 41335
    assert body["plans"][0]["price"]["gst"] == 6305  # the breakdown comes from Django
    assert body["plans"][-1]["just_over_budget"] is True

    assert Preferences.objects.get(application=application).keys == KEYS_UPDATE
    assert Preferences.objects.get(application=application).source == Preferences.Source.ASSISTANT
    assert list(ChatMessage.objects.values_list("role", flat=True)) == ["customer", "assistant"]
    assert Quote.objects.filter(application=application).count() == 4
    assert {p["quote_id"] for p in body["plans"]} == set(Quote.objects.values_list("pk", flat=True))


def test_ai_log_has_meta_and_no_message_text(client, application, ai):
    chat(client, application)
    entry = AILog.objects.get()
    assert entry.pipeline == AILog.Pipeline.ASSISTANT and entry.ok
    assert (entry.model, entry.prompt_version, entry.latency_ms) == (
        "qwen/qwen3.8-27b", "understand_ask.v1+explain_plans.v1", 3120)
    assert entry.output["django_guard"] == {"passed": True, "problems": []}
    assert "office" not in json.dumps(entry.output)


def test_only_keys_car_and_history_are_sent(client, application, ai):
    chat(client, application)
    sent = ai.requests[0]
    assert set(sent) == {"application_id", "message", "keys", "car", "history"}
    assert sent["car"] == {"model": "Velora Hatch 1.2 VX", "engine_cc": 1197, "ex_showroom_price": 800000,
                           "zone": "A", "standard_idv": 760000}
    text = json.dumps(sent)
    for personal in ("Rahul", "9876543210", "rahul@example.com", "MA3EWDE1S00123456",
                     str(application.customer.user_id) + ","):
        assert personal not in text
    assert client.session.session_key not in text


def test_history_is_the_last_10_turns_in_order(client, application, ai):
    for i in range(12):
        ChatMessage.objects.create(application=application, role="customer", text=f"turn {i}")
    chat(client, application, "budget 42k")
    assert [t["text"] for t in ai.requests[0]["history"]] == [f"turn {i}" for i in range(2, 12)]


def test_stored_keys_are_sent_and_kept(client, application, ai):
    Preferences.objects.create(application=application, keys={"parking": "street", "bogus": 1})
    ai.respond = (200, ai_answer(stored={"parking": "street"}))
    body = chat(client, application).json()
    assert ai.requests[0]["keys"] == {"parking": "street"}  # invalid stored keys aren't sent
    assert body["keys"] == {"parking": "street", **KEYS_UPDATE}


# --- The second guard ------------------------------------------------------------------------

def test_wrong_total_is_replaced_by_django_numbers_and_template(client, application, ai):
    answer = ai_answer()
    answer["plans"][0]["total"] = 39999  # the AI service says Monsoon Guard is cheaper than it is
    ai.respond = (200, answer)
    body = chat(client, application).json()
    assert body["plans"][0]["total"] == 41335
    assert body["reply"] != GOOD_REPLY
    assert body["reply"].startswith("I've noted a budget of up to ₹42,000")
    assert "39,999" not in body["reply"]
    guard = AILog.objects.get().output["django_guard"]
    assert guard["passed"] is False and "MG total 39999 is not 41335" in guard["problems"]


@pytest.mark.parametrize("reply", [
    "Monsoon Guard costs ₹39,999 today.",
    "Monsoon Guard is only 38k.",
    "Total Care is free for you.",
])
def test_reply_with_an_amount_django_didnt_calculate_is_replaced(client, application, ai, reply):
    ai.respond = (200, ai_answer(reply=reply))
    body = chat(client, application).json()
    assert body["reply"] != reply
    assert "₹1,482" in body["reply"]  # the template, from Django's own ranking


def test_plan_that_isnt_in_django_ranking_is_dropped(client, application, ai):
    answer = ai_answer()
    answer["plans"].append({"code": "PLATINUM", "total": 1, "reasons": []})
    ai.respond = (200, answer)
    body = chat(client, application).json()
    assert "PLATINUM" not in [p["code"] for p in body["plans"]]


def test_invalid_keys_update_values_are_dropped(client, application, ai):
    answer = ai_answer()
    answer["keys_update"] = dict(KEYS_UPDATE, deductible=1234, premium=0, coverage_amount=2_000_000)
    ai.respond = (200, answer)
    body = chat(client, application).json()
    assert body["keys"] == KEYS_UPDATE


def test_custom_plan_is_priced_by_django(client, application, ai):
    config = {"cover_level": "my_car_too", "coverage_amount": 800000, "addons": ["ZD"], "deductible": 0}
    ai.respond = (200, {"intent": "custom_plan", "keys_update": {}, "plans": [
        {"code": "CUSTOM", "total": 41406, "config": config, "reasons": []}],
        "reply": "Your own plan comes to ₹41,406 including GST.", "sources": [], "guard": {}, "meta": {}})
    body = chat(client, application, "build my own with zero dep, 8 lakh cover").json()
    assert body["reply"] == "Your own plan comes to ₹41,406 including GST."
    assert body["plans"][0]["code"] == "CUSTOM" and body["plans"][0]["total"] == 41406
    assert Quote.objects.get().plan is None


def test_policy_answer_keeps_real_sources_only(client, application, ai):
    ai.respond = (200, {"intent": "policy_question", "keys_update": {}, "plans": [],
                        "reply": "Engine protection covers water damage [ADD-EP-1].",
                        "sources": ["ADD-EP-1", "ADD-XX-9"], "guard": {}, "meta": {}})
    body = chat(client, application, "does engine protection cover water?").json()
    assert body["sources"] == ["ADD-EP-1"]
    assert body["plans"] == []


# --- When the AI service is down ------------------------------------------------------------

@pytest.mark.parametrize("respond", [(504, {}), (502, {}), httpx.ConnectError("refused"),
                                     (200, {"reply": "no plans or keys"})])
def test_ai_failure_is_offline_and_keeps_the_history(client, application, ai, respond):
    ai.respond = respond
    response = chat(client, application)
    assert response.status_code == 503
    assert response.json()["offline"] is True
    assert response.json()["reply"] == OFFLINE_REPLY
    assert list(ChatMessage.objects.values_list("role", flat=True)) == ["customer"]
    assert not AILog.objects.get().ok


def test_chat_survives_the_ai_service_restarting(client, application, ai):
    assert chat(client, application, "hi").status_code == 200
    ai.respond = httpx.ConnectError("restarting")
    assert chat(client, application, "budget 42k").status_code == 503
    ai.respond = (200, ai_answer())
    assert chat(client, application, "budget 42k").status_code == 200
    # Everything said so far was kept and sent again
    assert [t["text"] for t in ai.requests[-1]["history"]] == ["hi", GOOD_REPLY, "budget 42k"]
    history = client.get(f"/api/applications/{application.pk}/chat").json()["messages"]
    assert [m["role"] for m in history] == ["customer", "assistant", "customer", "customer", "assistant"]


# --- Requests and permissions ---------------------------------------------------------------

@pytest.mark.parametrize(("body", "code"), [
    ({"message": "x" * 501}, "MESSAGE_TOO_LONG"),
    ({"message": "   "}, "EMPTY_MESSAGE"),
    ({"message": 42}, "EMPTY_MESSAGE"),
    ({"message": "hi", "keys": {"budget_max": 1}}, "BAD_FIELDS"),
    ({}, "BAD_FIELDS"),
])
def test_bad_messages(client, application, ai, body, code):
    response = client.post(f"/api/applications/{application.pk}/chat", body, content_type="application/json")
    assert response.status_code == 400 and response.json()["code"] == code
    assert ai.requests == []


def test_500_characters_is_allowed(client, application, ai):
    assert chat(client, application, "x" * 500).status_code == 200


def test_someone_elses_application_is_404(client, ai):
    other_user = User.objects.create_user("cust-9123456789")
    other_user.groups.add(Group.objects.get(name="customer"))
    other = Application.objects.create(customer=Customer.objects.create(user=other_user, phone="9123456789"))
    assert chat(client, other).status_code == 404
    assert client.get(f"/api/applications/{other.pk}/chat").status_code == 404


def test_ops_reviewer_and_anonymous_are_refused(application, ai):
    ops = User.objects.create_user("reviewer")
    ops.groups.add(Group.objects.get(name="ops_reviewer"))
    c = Client()
    c.force_login(ops)
    assert chat(c, application).status_code == 403
    assert chat(Client(), application).status_code == 403


def test_without_a_confirmed_car_or_city(client, application, ai):
    Vehicle.objects.filter(application=application).update(confirmed_by_customer=False)
    assert chat(client, application).json()["code"] == "VEHICLE_REQUIRED"
    Vehicle.objects.filter(application=application).update(confirmed_by_customer=True)
    Customer.objects.filter(pk=application.customer_id).update(zone="")
    assert chat(client, application).json()["code"] == "DETAILS_REQUIRED"


def test_closed_application(client, application, ai):
    Application.objects.filter(pk=application.pk).update(status=Application.Status.ISSUED)
    assert chat(client, application).status_code == 409


def test_chat_is_limited_to_20_messages_a_minute(client, application, ai):
    cache.clear()
    for _ in range(20):
        assert chat(client, application, "hi").status_code == 200
    assert chat(client, application, "hi").status_code == 429
    # Reading the history isn't limited by the chat throttle
    assert client.get(f"/api/applications/{application.pk}/chat").status_code == 200


def test_csrf_is_required(customer_user, application, ai):
    c = Client(enforce_csrf_checks=True)
    c.force_login(customer_user)
    assert chat(c, application).status_code == 403
