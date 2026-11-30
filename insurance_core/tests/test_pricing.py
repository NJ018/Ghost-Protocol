"""Fixed figures from docs/design.md section 6 and the plan catalogue in section 7."""

import pytest

from insurance_core.pricing import (
    AddonNeedsOwnDamage,
    CoverageOutOfBand,
    PricingError,
    cc_band,
    idv_band,
    plan_config,
    price,
    standard_idv,
)
from insurance_core.recommend import load_plans

# The worked-example car: Velora Hatch 1.2 VX petrol, 1197cc, ex-showroom Rs 8,00,000
VELORA = {"engine_cc": 1197, "ex_showroom_price": 800000}
DELHI = "A"


def catalogue_plan(code):
    return next(p for p in load_plans() if p["code"] == code)


def amounts(result):
    return {line["code"]: line["amount"] for line in result["lines"]}


def test_standard_idv_and_band():
    assert standard_idv(800000) == 760000
    assert idv_band(760000) == {"min": 684000, "max": 836000}


@pytest.mark.parametrize(
    ("cc", "band"),
    [(796, "upto_1000"), (1000, "upto_1000"), (1001, "1001_1500"), (1197, "1001_1500"),
     (1500, "1001_1500"), (1501, "above_1500"), (2179, "above_1500")],
)
def test_cc_band_edges(cc, band):
    assert cc_band(cc) == band


def test_monsoon_guard_worked_example():
    result = price(plan_config(catalogue_plan("MG")), VELORA, DELHI)
    assert result["idv"] == 760000
    assert amounts(result) == {
        "OWN_DAMAGE": 19760,
        "THIRD_PARTY": 10640,
        "PA_COVER": 450,
        "ADDON:ZD": 3040,
        "ADDON:EP": 1140,
    }
    assert (result["net"], result["gst"], result["total"]) == (35030, 6305, 41335)


def test_custom_plan_higher_coverage_zero_dep_only():
    config = {"cover_level": "my_car_too", "coverage_amount": 800000, "addons": ["ZD"], "deductible": 0}
    result = price(config, VELORA, DELHI)
    assert result["net"] == 35090
    assert result["total"] == 41406


@pytest.mark.parametrize(
    ("code", "total"),
    [("TPS", 13086), ("CB", 36403), ("CS", 34424), ("CP", 40343), ("MG", 41335), ("TC", 43482)],
)
def test_catalogue_totals_at_standard_idv(code, total):
    assert price(plan_config(catalogue_plan(code)), VELORA, DELHI)["total"] == total


def test_city_saver_deductible_is_a_separate_negative_line():
    lines = amounts(price(plan_config(catalogue_plan("CS")), VELORA, DELHI))
    assert lines["OWN_DAMAGE"] == 19760
    assert lines["DEDUCTIBLE_DISCOUNT"] == -1976


def test_third_party_only_has_no_own_damage_or_deductible():
    result = price(plan_config(catalogue_plan("TPS")), VELORA, DELHI)
    assert set(amounts(result)) == {"THIRD_PARTY", "PA_COVER"}
    assert result["deductible"] is None


def test_zone_b_is_cheaper_than_zone_a():
    config = plan_config(catalogue_plan("CB"))
    assert price(config, VELORA, "B")["total"] < price(config, VELORA, "A")["total"]


def test_coverage_band_edges_are_allowed():
    for amount in (684000, 836000):
        config = {"cover_level": "my_car_too", "coverage_amount": amount}
        assert price(config, VELORA, DELHI)["idv"] == amount


@pytest.mark.parametrize("amount", [683999, 836001, 1000000])
def test_coverage_outside_band_raises_with_the_allowed_range(amount):
    config = {"cover_level": "my_car_too", "coverage_amount": amount}
    with pytest.raises(CoverageOutOfBand) as err:
        price(config, VELORA, DELHI)
    assert (err.value.min, err.value.max) == (684000, 836000)
    assert err.value.code == "COVERAGE_OUT_OF_BAND"


def test_legal_minimum_with_zero_dep_raises():
    config = {"cover_level": "legal_minimum", "addons": ["ZD"]}
    with pytest.raises(AddonNeedsOwnDamage) as err:
        price(config, VELORA, DELHI)
    assert err.value.addons == ["ZD"]


def test_legal_minimum_can_add_roadside_assistance():
    # RSA doesn't depend on own-damage cover (rates.json: needs_own_damage false)
    result = price({"cover_level": "legal_minimum", "addons": ["RSA"]}, VELORA, DELHI)
    assert result["net"] == 10640 + 450 + 299


@pytest.mark.parametrize(
    ("config", "zone"),
    [
        ({"cover_level": "my_car_too", "addons": ["XX"]}, "A"),
        ({"cover_level": "my_car_too", "deductible": 1000}, "A"),
        ({"cover_level": "legal_minimum", "deductible": 2500}, "A"),
        ({"cover_level": "everything"}, "A"),
        ({"cover_level": "my_car_too"}, "C"),
        ({"cover_level": "my_car_too", "coverage_amount": 760000.5}, "A"),
    ],
)
def test_configurations_we_dont_sell_raise(config, zone):
    with pytest.raises(PricingError):
        price(config, VELORA, zone)


def test_repeated_addon_is_charged_once():
    once = price({"cover_level": "my_car_too", "addons": ["ZD"]}, VELORA, DELHI)
    twice = price({"cover_level": "my_car_too", "addons": ["ZD", "ZD"]}, VELORA, DELHI)
    assert once["total"] == twice["total"]


def test_result_is_plain_json():
    import json

    result = price(plan_config(catalogue_plan("TC")), VELORA, DELHI)
    assert json.loads(json.dumps(result)) == result
