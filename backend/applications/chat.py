"""The assistant chat: POST and GET /api/applications/{id}/chat (design section 8.2).

POST sends one message to the AI service with only the preference keys, car details and
the last 10 turns, never who the customer is. Then the second guard: Django prices every
plan in the reply again with insurance_core, shows only its own numbers, and replaces the
reply with its own template if any amount in it isn't one Django calculated.
"""

import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

import ai_client
from accounts.permissions import IsCustomer
from applications.models import AILog, Application, ChatMessage, Plan, Preferences, Quote, Vehicle
from insurance_core import explain, terms
from insurance_core.pricing import PricingError, idv_band, price, standard_idv
from insurance_core.recommend import clean_keys, recommend

log = logging.getLogger(__name__)

MAX_MESSAGE_CHARS = 500
HISTORY_TURNS = 10
OFFLINE_REPLY = "The assistant is offline, you can still use the questions above."
POLICY_FALLBACK = "I can't answer that reliably right now. The plan cards list what each plan covers."
GENERIC_FALLBACK = "Sorry, I couldn't put that answer together. You can still use the questions above."
CLOSED = {Application.Status.ISSUED, Application.Status.REJECTED, Application.Status.IN_REVIEW}


def _error(code, message, http_status):
    return Response({"code": code, "detail": message}, status=http_status)


class ChatView(APIView):
    permission_classes = [IsCustomer]
    throttle_scope = "chat"  # 20 messages a minute (auth.md)

    def get_throttles(self):
        # Reading the history doesn't count towards the chat limit.
        throttles = super().get_throttles()
        if self.request.method != "POST":
            throttles = [t for t in throttles if not isinstance(t, ScopedRateThrottle)]
        return throttles

    def _application(self, request, application_id):
        # Someone else's application is a 404, not a 403: its existence isn't revealed (auth.md).
        return get_object_or_404(Application.objects.select_related("customer"), pk=application_id,
                                 customer__user=request.user)

    def get(self, request, application_id):
        application = self._application(request, application_id)
        prefs = Preferences.objects.filter(application=application).first()
        messages = [{"role": m.role, "text": m.text, "created_at": m.created_at}
                    for m in application.chat_messages.all()]
        return Response({"messages": messages, "keys": prefs.keys if prefs else {}})

    def post(self, request, application_id):
        if not isinstance(request.data, dict) or set(request.data) != {"message"}:
            return _error("BAD_FIELDS", "Send only a message.", status.HTTP_400_BAD_REQUEST)
        message = request.data["message"]
        if not isinstance(message, str) or not message.strip():
            return _error("EMPTY_MESSAGE", "Type a message first.", status.HTTP_400_BAD_REQUEST)
        message = message.strip()
        if len(message) > MAX_MESSAGE_CHARS:
            return _error("MESSAGE_TOO_LONG", f"Messages can be at most {MAX_MESSAGE_CHARS} characters.",
                          status.HTTP_400_BAD_REQUEST)

        application = self._application(request, application_id)
        if application.status in CLOSED:
            return _error("APPLICATION_CLOSED", "This application can't be changed any more.",
                          status.HTTP_409_CONFLICT)
        vehicle = Vehicle.objects.filter(application=application).first()
        if vehicle is None or not vehicle.confirmed_by_customer:
            return _error("VEHICLE_REQUIRED", "Confirm your car details first.", status.HTTP_409_CONFLICT)
        zone = application.customer.zone
        if not zone:
            return _error("DETAILS_REQUIRED", "Enter your city first.", status.HTTP_409_CONFLICT)

        car = {"engine_cc": vehicle.engine_cc, "ex_showroom_price": vehicle.ex_showroom_price}
        prefs, _ = Preferences.objects.get_or_create(application=application)
        stored, _ = clean_keys(prefs.keys)
        stored = {k: v for k, v in stored.items() if v is not None}
        latest = list(application.chat_messages.order_by("-created_at", "-id")[:HISTORY_TURNS])
        history = [{"role": m.role, "text": m.text} for m in reversed(latest)]
        ChatMessage.objects.create(application=application, role=ChatMessage.Role.CUSTOMER, text=message)

        payload = {
            "application_id": str(application.pk),
            "message": message,
            "keys": stored,
            "car": {
                "model": f"{vehicle.make} {vehicle.model} {vehicle.variant}".strip(),
                "engine_cc": vehicle.engine_cc,
                "ex_showroom_price": vehicle.ex_showroom_price,
                "zone": zone,
                "standard_idv": standard_idv(vehicle.ex_showroom_price),
            },
            "history": history,
        }
        try:
            answer = ai_client.assistant_message(payload)
        except ai_client.AIServiceError as exc:
            level = logging.ERROR if exc.kind in ("config", "bad_request") else logging.WARNING
            log.log(level, "Assistant failed for application %s: %s (%s)", application.pk, exc, exc.kind)
            AILog.objects.create(application=application, pipeline=AILog.Pipeline.ASSISTANT, ok=False,
                                 output={"error": exc.kind, "status": exc.status})
            return Response({"offline": True, "reply": OFFLINE_REPLY, "keys": stored},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)

        keys, changed = merge_keys(stored, answer.get("keys_update"), car)
        checked = second_guard(answer, keys, changed, car, zone)

        with transaction.atomic():
            if changed:
                prefs.keys = keys
                prefs.source = Preferences.Source.ASSISTANT
                prefs.save(update_fields=["keys", "source", "updated_at"])
            cards = [save_card(application, card) for card in checked["cards"]]
            ChatMessage.objects.create(application=application, role=ChatMessage.Role.ASSISTANT,
                                       text=checked["reply"])
            meta = answer.get("meta") or {}
            AILog.objects.create(
                application=application,
                pipeline=AILog.Pipeline.ASSISTANT,
                model=str(meta.get("model", ""))[:80],
                prompt_version=str(meta.get("prompt_version", ""))[:40],
                latency_ms=meta.get("latency_ms") if isinstance(meta.get("latency_ms"), int) else None,
                ok=True,
                # Which keys changed and what the guards found; not the customer's words.
                output={
                    "intent": answer.get("intent"),
                    "keys_changed": sorted(changed),
                    "plans": [c["code"] for c in cards],
                    "ai_guard": answer.get("guard"),
                    "django_guard": {"passed": checked["passed"], "problems": checked["problems"]},
                },
            )

        return Response({
            "offline": False,
            "intent": answer.get("intent"),
            "reply": checked["reply"],
            "keys": keys,
            "changed_keys": sorted(changed),
            "plans": cards,
            "sources": checked["sources"],
        })


def merge_keys(stored, update, car):
    """Apply the assistant's keys_update to the stored keys. Values the questions don't allow
    are dropped, and so is a coverage amount outside this car's band."""
    new, dropped = clean_keys(update if isinstance(update, dict) else {})
    if dropped:
        log.warning("Assistant sent keys Django doesn't accept: %s", dropped)
    if isinstance(new.get("coverage_amount"), int):
        band = idv_band(standard_idv(car["ex_showroom_price"]))
        if not band["min"] <= new["coverage_amount"] <= band["max"]:
            del new["coverage_amount"]
    keys = {**stored, **new}
    keys = {k: v for k, v in keys.items() if v is not None}
    changed = {k: v for k, v in new.items() if stored.get(k) != v}
    return keys, changed


def second_guard(answer, keys, changed, car, zone):
    """Django's own numbers for every plan in the reply, and its template if anything differs.

    Returns {"reply", "cards", "sources", "passed", "problems"}. Cards carry only Django's
    prices; the AI service's totals are only compared, never shown.
    """
    problems = []
    intent = answer.get("intent")
    ai_plans = [p for p in answer.get("plans", []) if isinstance(p, dict)]

    recommendation = None
    if ai_plans and intent != "custom_plan":
        try:
            recommendation = recommend(keys, car, zone)
        except PricingError as exc:
            problems.append(f"can't rank with these keys: {exc}")
    ours = {}
    if recommendation:
        for plan in recommendation["plans"]:
            ours[plan["code"]] = {"plan": plan, "just_over": False}
        if recommendation["just_over_budget"]:
            ours[recommendation["just_over_budget"]["code"]] = {"plan": recommendation["just_over_budget"],
                                                               "just_over": True}

    cards, quotes = [], []
    for ai_plan in ai_plans:
        code = ai_plan.get("code")
        if code == Quote.CUSTOM:
            try:
                quote = price(ai_plan.get("config") or {}, car, zone)
            except (PricingError, TypeError, AttributeError) as exc:
                problems.append(f"custom plan can't be priced: {exc}")
                continue
            quotes.append(quote)
            if ai_plan.get("total") != quote["total"]:
                problems.append(f"CUSTOM total {ai_plan.get('total')} is not {quote['total']}")
            cards.append({"code": Quote.CUSTOM, "name": "Your own plan", "total": quote["total"], "price": quote,
                          "reasons": [], "just_over_budget": False, "over_budget_by": 0})
        elif code in ours:
            plan, just_over = ours[code]["plan"], ours[code]["just_over"]
            if ai_plan.get("total") != plan["total"]:
                problems.append(f"{code} total {ai_plan.get('total')} is not {plan['total']}")
            cards.append({"code": code, "name": plan["name"], "total": plan["total"], "price": plan["price"],
                          "reasons": [r["code"] for r in plan["reasons"]], "just_over_budget": just_over,
                          "over_budget_by": plan["over_budget_by"]})
        else:
            problems.append(f"plan {code!r} is not in our ranking")

    sources = [s for s in answer.get("sources", []) if isinstance(s, str) and terms.get_section(s)]
    reply = answer["reply"]
    allowed = explain.allowed_amounts(keys, recommendation, quotes)
    allowed |= set(idv_band(standard_idv(car["ex_showroom_price"])).values())
    for section_id in sources:
        allowed |= explain.amounts_in_text(terms.get_section(section_id)["text"])
    unknown = explain.unknown_amounts(reply, allowed)
    if unknown:
        problems.append(f"amounts Django didn't calculate: {unknown}")
    if explain.says_free(reply):
        problems.append("says something is free")

    if not problems:
        return {"reply": reply, "cards": cards, "sources": sources, "passed": True, "problems": []}

    log.warning("Assistant reply replaced by Django's template: %s", problems)
    if recommendation:
        reply = explain.recommendation_reply(recommendation, changed)
        cards = [_card(p, False) for p in recommendation["plans"]]
        if recommendation["just_over_budget"]:
            cards.append(_card(recommendation["just_over_budget"], True))
    elif quotes:
        reply = explain.custom_plan_reply(quotes[0], changed)
    elif intent == "policy_question":
        reply, sources = POLICY_FALLBACK, []
    else:
        reply, cards = GENERIC_FALLBACK, []
    return {"reply": reply, "cards": cards, "sources": sources, "passed": False, "problems": problems}


def _card(plan, just_over):
    return {"code": plan["code"], "name": plan["name"], "total": plan["total"], "price": plan["price"],
            "reasons": [r["code"] for r in plan["reasons"]], "just_over_budget": just_over,
            "over_budget_by": plan["over_budget_by"]}


def save_card(application, card):
    """Every price shown to the customer is saved as a quote (design section 3)."""
    quote = card["price"]
    config = {"cover_level": quote["cover_level"], "coverage_amount": quote["idv"], "addons": quote["addons"],
              "deductible": quote["deductible"] or 0}
    saved = Quote.objects.create(
        application=application,
        plan=None if card["code"] == Quote.CUSTOM else Plan.objects.get(code=card["code"]),
        config=config, idv=quote["idv"], breakdown=quote, total=quote["total"],
    )
    return {**card, "quote_id": saved.pk}
