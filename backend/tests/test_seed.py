import io

import pytest
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import Client

from applications.models import Plan, PriceListEntry

pytestmark = pytest.mark.django_db

PLAN_CODES = ["TPS", "CB", "CS", "CP", "MG", "TC"]


def seed():
    call_command("seed", stdout=io.StringIO())


def snapshot():
    return (
        list(Plan.objects.order_by("code").values()),
        list(PriceListEntry.objects.order_by("id").values()),
        list(Group.objects.order_by("name").values_list("id", "name")),
    )


def test_seed_loads_six_plans_in_catalogue_order():
    seed()
    assert list(Plan.objects.values_list("code", flat=True)) == PLAN_CODES


def test_seed_plans_match_the_design():
    seed()
    tps = Plan.objects.get(code="TPS")
    assert not tps.own_damage and tps.addons == [] and tps.deductible is None
    assert Plan.objects.get(code="CS").deductible == 5000
    assert Plan.objects.get(code="TC").addons == ["ZD", "EP", "RTI", "RSA"]


def test_seed_creates_both_groups():
    seed()
    assert set(Group.objects.values_list("name", flat=True)) >= {"customer", "ops_reviewer"}


def test_seed_loads_price_list_with_worked_example_car():
    seed()
    car = PriceListEntry.objects.get(make="Velora", model="Hatch", variant="1.2 VX", fuel="petrol")
    assert (car.engine_cc, car.ex_showroom_price) == (1197, 800000)
    assert 8 <= PriceListEntry.objects.count() <= 12


def test_price_list_has_a_car_in_every_cc_band():
    seed()
    ccs = list(PriceListEntry.objects.values_list("engine_cc", flat=True))
    assert any(cc <= 1000 for cc in ccs)
    assert any(1001 <= cc <= 1500 for cc in ccs)
    assert any(cc > 1500 for cc in ccs)


def test_running_seed_twice_changes_nothing():
    seed()
    before = snapshot()
    seed()
    assert snapshot() == before


def test_plans_endpoint_needs_login():
    seed()
    assert Client().get("/api/plans").status_code == 403


def test_plans_endpoint_returns_catalogue():
    seed()
    client = Client()
    client.force_login(User.objects.create_user("someone"))
    response = client.get("/api/plans")
    assert response.status_code == 200
    body = response.json()
    assert [p["code"] for p in body] == PLAN_CODES
    assert body[4] == {
        "code": "MG",
        "name": "Monsoon Guard",
        "own_damage": True,
        "addons": ["ZD", "EP"],
        "deductible": 0,
        "tags": ["own_damage", "zero_dep", "engine_protection"],
        "summary": body[4]["summary"],
    }
