"""The seed files in data/ are well formed and agree with each other.

Pricing figures themselves are tested in step 5 (test_pricing.py).
"""

import json

import pytest

import insurance_core


def load(name):
    with open(insurance_core.DATA_DIR / name, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def rates():
    return load("rates.json")


@pytest.fixture(scope="module")
def plans():
    return load("plans.json")["plans"]


@pytest.fixture(scope="module")
def sections():
    return load("policy_terms.json")["sections"]


def test_rates_cover_every_cc_band(rates):
    bands = [b["code"] for b in rates["cc_bands"]]
    assert bands == ["upto_1000", "1001_1500", "above_1500"]
    assert set(rates["third_party_3yr"]) == set(bands)
    assert set(rates["own_damage_rate"]) == set(bands)
    for band in bands:
        assert set(rates["own_damage_rate"][band]) == {"A", "B"}


def test_rates_match_design_section_6(rates):
    assert rates["third_party_3yr"] == {"upto_1000": 6521, "1001_1500": 10640, "above_1500": 24596}
    assert rates["own_damage_rate"]["1001_1500"]["A"] == 0.026
    assert rates["pa_cover"] == 450
    assert rates["gst_rate"] == 0.18
    assert rates["deductible_discount"] == {"0": 0, "2500": 0.05, "5000": 0.10}


def test_six_plans_with_known_addons_and_deductibles(rates, plans):
    assert [p["code"] for p in plans] == ["TPS", "CB", "CS", "CP", "MG", "TC"]
    for plan in plans:
        assert set(plan["addons"]) <= set(rates["addons"])
        if plan["own_damage"]:
            assert str(plan["deductible"]) in rates["deductible_discount"]
        else:
            assert plan["addons"] == [] and plan["deductible"] is None


def test_policy_term_ids_are_unique(sections):
    ids = [s["id"] for s in sections]
    assert len(ids) == len(set(ids))


def test_every_plan_and_addon_has_terms(rates, plans, sections):
    covered = {code for s in sections for code in s["applies_to"]}
    for code in [p["code"] for p in plans] + list(rates["addons"]):
        assert code in covered, f"no policy terms for {code}"
