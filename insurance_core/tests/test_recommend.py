"""Ranking from docs/design.md section 7, including the worked example."""

import pytest

from insurance_core.pricing import CoverageOutOfBand, PricingError
from insurance_core.recommend import recommend

VELORA = {"engine_cc": 1197, "ex_showroom_price": 800000}
DELHI = "A"

# The worked-example customer from design section 7
WORKED_EXAMPLE = {
    "budget_max": 42000,
    "cover_level": "my_car_too",
    "usage": "daily_city",
    "parking": "street",
    "flood_area": "yes",
    "priorities": ["zero_dep", "engine_protection"],
    "deductible": 0,
}


def codes(plans):
    return [p["code"] for p in plans]


def reason_codes(plan):
    return [r["code"] for r in plan["reasons"]]


def test_worked_example_ranking():
    result = recommend(WORKED_EXAMPLE, VELORA, DELHI)
    assert codes(result["plans"]) == ["MG", "CP", "CB"]
    assert [p["score"] for p in result["plans"]] == [8, 4, 0]
    assert result["no_plan_in_budget"] is False

    just_over = result["just_over_budget"]
    assert just_over["code"] == "TC"
    assert just_over["score"] == 10
    assert just_over["over_budget_by"] == 1482
    assert just_over["over_budget_percent"] == 3.5

    assert {e["code"]: e["reason"] for e in result["excluded"]} == {
        "TPS": "CUSTOMER_WANTS_OWN_DAMAGE",
        "CS": "DEDUCTIBLE_TOO_HIGH",
    }


def test_worked_example_reason_codes():
    plans = {p["code"]: p for p in recommend(WORKED_EXAMPLE, VELORA, DELHI)["plans"]}
    assert reason_codes(plans["MG"]) == [
        "MATCHED_PRIORITY:zero_dep",
        "MATCHED_PRIORITY:engine_protection",
        "FLOOD_AREA_ENGINE_COVER",
        "WITHIN_BUDGET",
    ]
    assert reason_codes(plans["CP"]) == ["MATCHED_PRIORITY:zero_dep", "DAILY_CITY_ROADSIDE", "WITHIN_BUDGET"]
    assert reason_codes(plans["CB"]) == ["WITHIN_BUDGET"]


def test_every_plan_carries_its_price_breakdown():
    for plan in recommend(WORKED_EXAMPLE, VELORA, DELHI)["plans"]:
        assert plan["price"]["total"] == plan["total"]
        assert plan["price"]["lines"]


def test_legal_minimum_returns_only_tps():
    keys = {"budget_max": 20000, "cover_level": "legal_minimum"}
    result = recommend(keys, VELORA, DELHI)
    assert codes(result["plans"]) == ["TPS"]
    assert result["just_over_budget"] is None
    assert len(result["excluded"]) == 5


def test_same_answers_give_the_same_ranking():
    first = recommend(WORKED_EXAMPLE, VELORA, DELHI)
    for _ in range(5):
        assert recommend(dict(WORKED_EXAMPLE), VELORA, DELHI) == first


def test_lowest_price_priority_rewards_the_three_cheapest_in_budget():
    keys = {"budget_max": 42000, "cover_level": "my_car_too", "priorities": ["lowest_price"]}
    plans = {p["code"]: p for p in recommend(keys, VELORA, DELHI)["plans"]}
    # In budget, cheapest first: CS 34,424, CB 36,403, CP 40,343
    assert codes(recommend(keys, VELORA, DELHI)["plans"]) == ["CS", "CB", "CP"]
    assert "LOWEST_PRICE_RANK:1" in reason_codes(plans["CS"])
    assert plans["CS"]["score"] == 3


def test_flood_not_sure_and_long_trips_points():
    keys = {"budget_max": 50000, "cover_level": "my_car_too", "flood_area": "not_sure", "usage": "long_trips"}
    plans = {p["code"]: p for p in recommend(keys, VELORA, DELHI)["plans"]}
    # TC: engine protection 1 + roadside 2
    assert plans["TC"]["score"] == 3
    assert "FLOOD_UNSURE_ENGINE_COVER" in reason_codes(plans["TC"])
    assert "LONG_TRIPS_ROADSIDE" in reason_codes(plans["TC"])


def test_budget_below_every_plan_shows_the_cheapest_plans_and_says_so():
    # Decision recorded in design section 7: show the 3 cheapest plans, cheapest first,
    # each with how far over budget it is, and no separate "just over" card.
    keys = {"budget_max": 20000, "cover_level": "my_car_too", "priorities": ["zero_dep"]}
    result = recommend(keys, VELORA, DELHI)
    assert result["no_plan_in_budget"] is True
    assert result["cheapest_total"] == 34424
    assert codes(result["plans"]) == ["CS", "CB", "CP"]
    assert [p["over_budget_by"] for p in result["plans"]] == [14424, 16403, 20343]
    assert all("OVER_BUDGET" in reason_codes(p) for p in result["plans"])
    assert result["just_over_budget"] is None


def test_fewer_than_three_in_budget_fills_with_cheapest_over_budget():
    keys = {"budget_max": 37000, "cover_level": "my_car_too", "deductible": 5000}
    result = recommend(keys, VELORA, DELHI)
    assert codes(result["plans"]) == ["CS", "CB", "CP"]
    assert [p["within_budget"] for p in result["plans"]] == [True, True, False]


def test_just_over_needs_a_higher_score_than_the_best_in_budget():
    # TC is 3.5% over budget but scores no more than MG here, so it isn't offered
    keys = {"budget_max": 42000, "cover_level": "my_car_too", "priorities": ["zero_dep", "engine_protection"],
            "deductible": 0}
    result = recommend(keys, VELORA, DELHI)
    assert result["just_over_budget"] is None


def test_just_over_needs_to_be_within_five_percent():
    keys = dict(WORKED_EXAMPLE, budget_max=41400)  # MG fits; TC at 43,482 is 5.03% over
    result = recommend(keys, VELORA, DELHI)
    assert result["just_over_budget"] is None


def test_no_budget_ranks_without_the_budget_filter():
    keys = dict(WORKED_EXAMPLE, budget_max=None)
    result = recommend(keys, VELORA, DELHI)
    assert result["budget_applied"] is False
    assert codes(result["plans"]) == ["TC", "MG", "CP"]
    assert all("NO_BUDGET_GIVEN" in reason_codes(p) for p in result["plans"])


def test_coverage_outside_band_raises():
    with pytest.raises(CoverageOutOfBand):
        recommend(dict(WORKED_EXAMPLE, coverage_amount=900000), VELORA, DELHI)


@pytest.mark.parametrize(
    "keys",
    [
        {"budget_max": 42000},
        {"budget_max": 42000, "cover_level": "everything"},
        {"budget_max": -5, "cover_level": "my_car_too"},
        {"budget_max": 42000, "cover_level": "my_car_too", "usage": "racing"},
        {"budget_max": 42000, "cover_level": "my_car_too", "priorities": ["free_car"]},
        {"budget_max": 42000, "cover_level": "my_car_too",
         "priorities": ["zero_dep", "engine_protection", "roadside_help", "lowest_price"]},
    ],
)
def test_bad_keys_raise(keys):
    with pytest.raises(PricingError):
        recommend(keys, VELORA, DELHI)
