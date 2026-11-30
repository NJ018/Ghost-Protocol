"""Plain-language replies built from pricing and ranking results, and the amount check
both guards use (docs/design.md section 8.2).

Used by the assistant (its ask and fallback replies, and its guard) and by Django (its
second guard and its own template reply), so both sides word things and check amounts
the same way. No AI here: every sentence is a template filled from the tool output.
"""

import re

from insurance_core.recommend import load_plans

# --- Money ---------------------------------------------------------------------------


def rupees(amount):
    """₹ with Indian digit grouping: 4133500 -> '₹41,33,500'."""
    digits = str(abs(int(amount)))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join(groups + [tail])
    return ("-" if amount < 0 else "") + "₹" + digits


_CURRENCY = r"(?:₹|\brs\.?|\binr)\s*"
_NUMBER = r"(\d[\d,]*(?:\.\d+)?)"
_SCALE = r"\s*(k|thousand|lakhs?|lacs?)?\b"
AMOUNT_PATTERNS = [
    re.compile(_CURRENCY + _NUMBER + _SCALE, re.IGNORECASE),  # ₹42,000  Rs. 8 lakh
    re.compile(r"\b" + _NUMBER + r"\s*(?:rupees|/-)", re.IGNORECASE),  # 42000 rupees  42,000/-
    re.compile(r"\b(\d{1,3}(?:,\d{2,3})+)\b"),  # 41,335 or 8,00,000 without a currency sign
    re.compile(r"\b" + _NUMBER + r"\s*(k|lakhs?|lacs?)\b", re.IGNORECASE),  # 42k  8 lakh
]
SCALES = {"k": 1_000, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000}


def amounts_in_text(text):
    """Every rupee amount written in the text, as whole rupees.

    Bare numbers without a currency sign, comma or scale ("1197cc", "2026", "3 plans")
    are not amounts, so they are left alone.
    """
    found = set()
    for pattern in AMOUNT_PATTERNS:
        for match in pattern.finditer(text or ""):
            number = float(match.group(1).replace(",", ""))
            scale = match.group(2).lower() if match.lastindex and match.lastindex >= 2 and match.group(2) else None
            found.add(int(round(number * SCALES.get(scale, 1))))
    return found


def amounts_in_quote(quote):
    """Every amount a price() result contains."""
    amounts = {quote["total"], quote["net"], quote["gst"], quote["idv"], quote["standard_idv"],
               quote["idv_band"]["min"], quote["idv_band"]["max"]}
    amounts |= {abs(line["amount"]) for line in quote["lines"]}
    if quote.get("deductible"):
        amounts.add(quote["deductible"])
    return amounts


def allowed_amounts(keys=None, recommendation=None, quotes=()):
    """Amounts a reply may mention: what the tools returned and what the customer said.
    Zero is never allowed: no plan is free, and "₹0" is what a prompt injection asks for."""
    allowed = set()
    for key in ("budget_max", "coverage_amount", "deductible"):
        if isinstance((keys or {}).get(key), int):
            allowed.add(keys[key])
    if recommendation:
        plans = list(recommendation["plans"])
        if recommendation.get("just_over_budget"):
            plans.append(recommendation["just_over_budget"])
        for plan in plans:
            allowed |= amounts_in_quote(plan["price"])
            allowed.add(plan.get("over_budget_by") or 0)
        if recommendation.get("cheapest_total"):
            allowed.add(recommendation["cheapest_total"])
        if recommendation.get("budget_max"):
            allowed.add(recommendation["budget_max"])
    for quote in quotes:
        allowed |= amounts_in_quote(quote)
    allowed.discard(0)
    return allowed


FREE_PATTERN = re.compile(
    r"\b(?:is|are|for|completely|totally)\s+free\b|\bfree of (?:cost|charge)\b|\bno charge\b|\bzero premium\b"
    r"|\bcosts? nothing\b",
    re.IGNORECASE,
)


def unknown_amounts(text, allowed):
    """Amounts in the text that aren't allowed. Empty means the text passes."""
    return sorted(amounts_in_text(text) - set(allowed))


def says_free(text):
    return bool(FREE_PATTERN.search(text or ""))


# --- Words for keys and reasons ------------------------------------------------------------

PLAN_NAMES = {p["code"]: p["name"] for p in load_plans()}

PRIORITY_WORDS = {
    "lowest_price": "a low price",
    "zero_dep": "zero depreciation",
    "engine_protection": "engine protection",
    "roadside_help": "roadside assistance",
    "invoice_value_back": "return to invoice",
}

REASON_WORDS = {
    "FLOOD_AREA_ENGINE_COVER": "engine protection for roads that flood",
    "FLOOD_UNSURE_ENGINE_COVER": "engine protection in case roads flood",
    "LONG_TRIPS_ROADSIDE": "roadside help on long trips",
    "DAILY_CITY_ROADSIDE": "roadside help for daily driving",
    "STREET_PARKING_INVOICE_COVER": "the invoice value back if a car parked on the street is stolen",
}


def _join(words):
    words = list(words)
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def describe_key(key, value):
    if key == "budget_max":
        return f"a budget of up to {rupees(value)}"
    if key == "cover_level":
        return "cover for your own car too" if value == "my_car_too" else "only the cover the law requires"
    if key == "usage":
        return {"daily_city": "daily city driving", "occasional": "occasional driving",
                "long_trips": "long trips"}.get(value, value)
    if key == "parking":
        return {"street": "parking on the street", "covered": "covered parking"}.get(value, value)
    if key == "flood_area":
        return {"yes": "roads that flood", "no": "no flooding", "not_sure": "possible flooding"}.get(value, value)
    if key == "priorities":
        return _join(PRIORITY_WORDS.get(p, p) for p in value) + (" as priorities" if len(value) > 1 else " as a priority")
    if key == "coverage_amount":
        return f"a coverage amount of {rupees(value)}"
    if key == "deductible":
        return "no deductible" if value == 0 else f"a deductible of {rupees(value)}"
    return f"{key}: {value}"


def describe_changes(changed):
    """'I've noted ...' for the keys the customer's message changed, or ''."""
    if not changed:
        return ""
    return "I've noted " + _join(describe_key(k, v) for k, v in changed.items()) + "."


def plan_reasons(plan):
    words = []
    for reason in plan.get("reasons", []):
        code = reason["code"] if isinstance(reason, dict) else reason
        if code.startswith("MATCHED_PRIORITY:"):
            word = PRIORITY_WORDS.get(code.split(":", 1)[1])
        elif code.startswith("LOWEST_PRICE_RANK:"):
            word = "one of the lowest prices"
        else:
            word = REASON_WORDS.get(code)
        if word and word not in words:
            words.append(word)
    return words


# --- Template replies --------------------------------------------------------------------


def recommendation_reply(recommendation, changed=None):
    """A complete reply about a recommend() result. Every amount comes from the result."""
    parts = [describe_changes(changed)] if changed else []
    plans = recommendation["plans"]
    names = [PLAN_NAMES.get(p["code"], p["code"]) for p in plans]
    if not plans:
        parts.append("None of our plans matches those answers. You can change them above.")
        return " ".join(parts)

    if recommendation.get("no_plan_in_budget"):
        parts.append(
            f"None of our plans fits a budget of {rupees(recommendation['budget_max'])}. "
            f"The cheapest is {rupees(recommendation['cheapest_total'])}, so here are the closest: {_join(names)}."
        )
    else:
        parts.append(f"These plans fit best: {_join(names)}.")
        reasons = plan_reasons(plans[0])
        if reasons:
            parts.append(f"{names[0]} gives you {_join(reasons)}.")
        over = [(name, p["over_budget_by"]) for name, p in zip(names, plans) if p.get("over_budget_by")]
        for name, amount in over:
            parts.append(f"{name} is {rupees(amount)} over your budget, as fewer than 3 plans fit it.")

    just_over = recommendation.get("just_over_budget")
    if just_over:
        parts.append(
            f"{PLAN_NAMES.get(just_over['code'], just_over['code'])} covers more of what you asked for "
            f"but is {rupees(just_over['over_budget_by'])} over your budget."
        )
    if not recommendation.get("budget_applied", True):
        parts.append("You haven't given a budget, so I've ranked them without one.")
    parts.append("Each card shows the full price breakdown.")
    return " ".join(parts)


def custom_plan_reply(quote, changed=None):
    parts = [describe_changes(changed)] if changed else []
    addons = quote.get("addons") or []
    extras = f" with {_join(_addon_words(addons))}" if addons else ""
    cover = "own-damage and third-party cover" if quote["cover_level"] == "my_car_too" else "third-party cover"
    parts.append(f"Your own plan with {cover}{extras} comes to {rupees(quote['total'])} including GST.")
    parts.append("The card shows the full price breakdown.")
    return " ".join(parts)


ADDON_WORDS = {"ZD": "zero depreciation", "EP": "engine protection", "RTI": "return to invoice",
               "RSA": "roadside assistance"}


def _addon_words(codes):
    return [ADDON_WORDS.get(c, c) for c in codes]
