"""Plan ranking (docs/design.md section 7).

filter -> price -> score -> sort -> top 3, plus one "just over your budget" plan.
Plain code with no randomness: the same keys, car and zone always give the same result,
and every point a plan scores comes with a reason code.
"""

import json
from functools import lru_cache

from insurance_core import DATA_DIR
from insurance_core.pricing import COVER_LEVELS, LEGAL_MINIMUM, PricingError, plan_config, price

TOP_N = 3
JUST_OVER_PERCENT = 5  # a plan up to 5% over budget_max can be shown as "just over your budget"

PRIORITIES = ("lowest_price", "zero_dep", "engine_protection", "roadside_help", "invoice_value_back")
MAX_PRIORITIES = 3
USAGES = ("daily_city", "occasional", "long_trips")
PARKINGS = ("covered", "street")
FLOOD_ANSWERS = ("yes", "no", "not_sure")


@lru_cache
def load_plans():
    with open(DATA_DIR / "plans.json", encoding="utf-8") as f:
        return json.load(f)["plans"]


def _check_keys(keys):
    """Refuse keys the questions on screen 4 can't produce, with a clear message."""
    if keys.get("cover_level") not in COVER_LEVELS:
        raise PricingError(f"cover_level is required and must be one of {', '.join(COVER_LEVELS)}")
    budget = keys.get("budget_max")
    if budget is not None and (not isinstance(budget, int) or budget <= 0):
        raise PricingError("budget_max must be a positive whole number of rupees")
    for key, allowed in (("usage", USAGES), ("parking", PARKINGS), ("flood_area", FLOOD_ANSWERS)):
        if keys.get(key) is not None and keys[key] not in allowed:
            raise PricingError(f"{key} must be one of {', '.join(allowed)}")
    priorities = keys.get("priorities") or []
    unknown = [p for p in priorities if p not in PRIORITIES]
    if unknown:
        raise PricingError(f"Unknown priority: {', '.join(unknown)}")
    if len(priorities) > MAX_PRIORITIES:
        raise PricingError(f"Pick at most {MAX_PRIORITIES} priorities")


def _filter(plans, keys):
    """Step 1. Returns (kept plans, excluded plans with the reason each was removed)."""
    kept, excluded = [], []
    wants_legal_minimum = keys["cover_level"] == LEGAL_MINIMUM
    max_deductible = keys.get("deductible")
    for plan in plans:
        if wants_legal_minimum and plan["own_damage"]:
            excluded.append({"code": plan["code"], "reason": "CUSTOMER_WANTS_LEGAL_MINIMUM"})
        elif not wants_legal_minimum and not plan["own_damage"]:
            excluded.append({"code": plan["code"], "reason": "CUSTOMER_WANTS_OWN_DAMAGE"})
        elif max_deductible is not None and (plan["deductible"] or 0) > max_deductible:
            excluded.append({"code": plan["code"], "reason": "DEDUCTIBLE_TOO_HIGH"})
        else:
            kept.append(plan)
    return kept, excluded


def _score(plan, keys):
    """Step 3, except the lowest-price points, which depend on the other plans' prices."""
    tags = set(plan["tags"])
    reasons = []
    for priority in keys.get("priorities") or []:
        if priority in tags:
            reasons.append({"code": f"MATCHED_PRIORITY:{priority}", "points": 3})

    if "engine_protection" in tags:
        if keys.get("flood_area") == "yes":
            reasons.append({"code": "FLOOD_AREA_ENGINE_COVER", "points": 2})
        elif keys.get("flood_area") == "not_sure":
            reasons.append({"code": "FLOOD_UNSURE_ENGINE_COVER", "points": 1})

    if "roadside_help" in tags:
        if keys.get("usage") == "long_trips":
            reasons.append({"code": "LONG_TRIPS_ROADSIDE", "points": 2})
        elif keys.get("usage") == "daily_city":
            reasons.append({"code": "DAILY_CITY_ROADSIDE", "points": 1})

    if "invoice_value_back" in tags and keys.get("parking") == "street":
        reasons.append({"code": "STREET_PARKING_INVOICE_COVER", "points": 1})
    return reasons


def recommend(keys, car, zone, plans=None):
    """Rank the catalogue for one customer.

    keys: the preference keys from design section 7. cover_level is required.
          budget_max may be None: then nothing is filtered on budget (design section 16)
          and the result says so with budget_applied = False.
    car:  {"engine_cc": int, "ex_showroom_price": int}
    zone: "A" or "B"

    Returns:
      plans             up to 3 plans. Those within budget come first (highest score, then
                        cheapest). If fewer than 3 fit the budget, the rest are filled with
                        the cheapest plans over budget, each with over_budget_by.
      just_over_budget  one plan that scores higher than the best plan within budget and costs
                        at most 5% more than budget_max, or None. It is not repeated in plans.
      no_plan_in_budget True when the budget is below every plan that passed the filter.
                        plans then holds the cheapest plans, cheapest first.
      cheapest_total    the lowest total of the plans that passed the filter.
      excluded          the plans removed by the filter, each with a reason code.
    """
    _check_keys(keys)
    plans = load_plans() if plans is None else plans
    budget = keys.get("budget_max")
    priorities = keys.get("priorities") or []

    kept, excluded = _filter(plans, keys)

    # Step 2: price. A coverage amount outside the band raises CoverageOutOfBand here.
    candidates = []
    for plan in kept:
        quote = price(plan_config(plan, keys.get("coverage_amount")), car, zone)
        candidates.append({
            "code": plan["code"],
            "name": plan["name"],
            "summary": plan.get("summary", ""),
            "tags": list(plan["tags"]),
            "total": quote["total"],
            "price": quote,
            "within_budget": budget is None or quote["total"] <= budget,
            "over_budget_by": 0 if budget is None else max(0, quote["total"] - budget),
            "reasons": _score(plan, keys),
        })

    # Step 3, last rule: the three cheapest plans within budget get +3, +2, +1.
    if "lowest_price" in priorities:
        in_budget = sorted((c for c in candidates if c["within_budget"]), key=lambda c: (c["total"], c["code"]))
        for rank, cand in enumerate(in_budget[:3], start=1):
            cand["reasons"].append({"code": f"LOWEST_PRICE_RANK:{rank}", "points": 4 - rank})

    for cand in candidates:
        cand["score"] = sum(r["points"] for r in cand["reasons"])

    # Step 4: sort.
    within = sorted((c for c in candidates if c["within_budget"]), key=lambda c: (-c["score"], c["total"], c["code"]))
    over = sorted((c for c in candidates if not c["within_budget"]), key=lambda c: (c["total"], c["code"]))

    # Step 5: just over budget. Only when at least one plan fits: if none does, the main
    # list already shows the cheapest plans with how far over budget each one is.
    just_over = None
    if within:
        best_score = within[0]["score"]
        limit_x100 = budget * (100 + JUST_OVER_PERCENT) if budget is not None else None
        close = [c for c in over if c["score"] > best_score and c["total"] * 100 <= limit_x100]
        if close:
            just_over = sorted(close, key=lambda c: (-c["score"], c["total"], c["code"]))[0]
            over = [c for c in over if c is not just_over]

    for cand in within:
        cand["reasons"].append({"code": "WITHIN_BUDGET" if budget is not None else "NO_BUDGET_GIVEN", "points": 0})
    for cand in over:
        cand["reasons"].append({"code": "OVER_BUDGET", "points": 0})
    if just_over:
        just_over["reasons"].append({"code": "JUST_OVER_BUDGET", "points": 0})
        just_over["over_budget_percent"] = round(just_over["over_budget_by"] * 100 / budget, 1)

    return {
        "budget_applied": budget is not None,
        "budget_max": budget,
        "plans": (within + over)[:TOP_N],
        "just_over_budget": just_over,
        "no_plan_in_budget": bool(candidates) and not within,
        "cheapest_total": min((c["total"] for c in candidates), default=None),
        "excluded": excluded,
    }


DEDUCTIBLES = (0, 2500, 5000)
KEY_NAMES = ("budget_max", "cover_level", "usage", "parking", "flood_area", "priorities", "coverage_amount",
             "deductible")


def clean_keys(raw):
    """Only the preference keys with values the questions on screen 4 allow (design section 7).

    For keys that come from outside: the assistant's understanding of a message, or what Django
    has stored. Returns (clean, dropped): dropped lists the key names left out. A key set to None
    is kept as None, meaning "not answered". Priorities lose unknown values and repeats, and keep
    at most the first 3. The coverage band depends on the car, so pricing checks that.
    """
    clean, dropped = {}, []
    for key, value in (raw or {}).items():
        if key not in KEY_NAMES:
            dropped.append(key)
            continue
        if value is None:
            clean[key] = None
            continue
        ok = False
        if key in ("budget_max", "coverage_amount"):
            ok = isinstance(value, int) and not isinstance(value, bool) and value > 0
        elif key == "deductible":
            ok = isinstance(value, int) and not isinstance(value, bool) and value in DEDUCTIBLES
        elif key == "cover_level":
            ok = value in COVER_LEVELS
        elif key == "usage":
            ok = value in USAGES
        elif key == "parking":
            ok = value in PARKINGS
        elif key == "flood_area":
            ok = value in FLOOD_ANSWERS
        elif key == "priorities" and isinstance(value, list):
            value = list(dict.fromkeys(p for p in value if p in PRIORITIES))[:MAX_PRIORITIES]
            ok = True
        if ok:
            clean[key] = value
        else:
            dropped.append(key)
    return clean, dropped
