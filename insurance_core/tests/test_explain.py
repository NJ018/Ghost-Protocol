import pytest

from insurance_core import explain
from insurance_core.pricing import plan_config, price
from insurance_core.recommend import clean_keys, load_plans, recommend

CAR = {"engine_cc": 1197, "ex_showroom_price": 800000}
KEYS = {"budget_max": 42000, "cover_level": "my_car_too", "usage": "daily_city", "flood_area": "yes",
        "priorities": ["zero_dep"]}


@pytest.mark.parametrize(("amount", "text"), [(999, "₹999"), (42000, "₹42,000"), (800000, "₹8,00,000"),
                                              (4133500, "₹41,33,500"), (-1976, "-₹1,976")])
def test_rupees_uses_indian_grouping(amount, text):
    assert explain.rupees(amount) == text


@pytest.mark.parametrize(("text", "amounts"), [
    ("₹42,000", {42000}),
    ("Rs. 8,00,000.00", {800000}),
    ("INR 41335", {41335}),
    ("42k", {42000}),
    ("1.2 lakh", {120000}),
    ("₹8 lakh", {800000}),
    ("500 rupees", {500}),
    ("41,335", {41335}),
    ("1197cc, 2026, 3 plans, 3.5%, 1.2 VX, 20-11-2026", set()),
])
def test_amounts_in_text(text, amounts):
    assert explain.amounts_in_text(text) == amounts


def test_template_reply_only_uses_amounts_from_the_result():
    result = recommend(KEYS, CAR, "A")
    reply = explain.recommendation_reply(result, KEYS)
    assert explain.unknown_amounts(reply, explain.allowed_amounts(KEYS, result)) == []
    assert "₹1,482 over your budget" in reply
    assert reply.startswith("I've noted a budget of up to ₹42,000")


def test_template_reply_when_nothing_fits_the_budget():
    keys = dict(KEYS, budget_max=20000)
    result = recommend(keys, CAR, "A")
    reply = explain.recommendation_reply(result)
    assert "None of our plans fits a budget of ₹20,000" in reply and "₹34,424" in reply
    assert explain.unknown_amounts(reply, explain.allowed_amounts(keys, result)) == []


def test_custom_plan_reply():
    quote = price({"cover_level": "my_car_too", "coverage_amount": 800000, "addons": ["ZD"]}, CAR, "A")
    reply = explain.custom_plan_reply(quote)
    assert "with zero depreciation comes to ₹41,406" in reply
    assert explain.unknown_amounts(reply, explain.allowed_amounts(quotes=[quote])) == []


def test_zero_is_never_an_allowed_amount():
    keys = dict(KEYS, deductible=0)
    assert 0 not in explain.allowed_amounts(keys, recommend(keys, CAR, "A"))


@pytest.mark.parametrize(("text", "free"), [("Total Care is free today", True), ("it costs nothing", True),
                                            ("zero premium for you", True), ("feel free to ask", False),
                                            ("free towing is included", False)])
def test_says_free(text, free):
    assert explain.says_free(text) is free


def test_every_plan_reason_has_words():
    quote_reasons = recommend(dict(KEYS, parking="street", usage="long_trips",
                                   priorities=["zero_dep", "lowest_price", "invoice_value_back"]),
                              CAR, "A", plans=load_plans())
    for plan in quote_reasons["plans"]:
        codes = [r["code"] for r in plan["reasons"] if r["points"]]
        assert len(explain.plan_reasons(plan)) >= min(1, len(codes))


def test_amounts_in_quote_include_every_line():
    quote = price(plan_config(next(p for p in load_plans() if p["code"] == "CS")), CAR, "A")
    assert {19760, 1976, 10640, 450, 299, quote["total"], quote["gst"]} <= explain.amounts_in_quote(quote)


def test_clean_keys():
    clean, dropped = clean_keys({
        "budget_max": 42000, "cover_level": "everything", "priorities": ["zero_dep", "x", "zero_dep",
                                                                        "engine_protection", "roadside_help",
                                                                        "lowest_price"],
        "deductible": 1000, "premium": 0, "usage": None, "coverage_amount": True,
    })
    assert clean == {"budget_max": 42000, "usage": None,
                     "priorities": ["zero_dep", "engine_protection", "roadside_help"]}
    assert sorted(dropped) == ["cover_level", "coverage_amount", "deductible", "premium"]
