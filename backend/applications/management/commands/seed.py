"""python manage.py seed: load reference data and create the role groups.

Safe to run any number of times: rows are matched on their natural key and
updated in place, so a second run changes nothing (docs/design.md section 3).
"""

import csv
import json

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

import insurance_core
from applications.models import Plan, PriceListEntry

GROUPS = ["customer", "ops_reviewer"]  # docs/auth.md, "Roles"
PRICE_LIST_CSV = settings.BASE_DIR / "data" / "seed" / "price_list.csv"


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandError(f"Can't read {path}: {exc}") from exc


class Command(BaseCommand):
    help = "Load plans and the car price list, and create the customer and ops_reviewer groups."

    @transaction.atomic
    def handle(self, *args, **options):
        for name in GROUPS:
            Group.objects.get_or_create(name=name)
        self.stdout.write(f"Groups: {', '.join(GROUPS)}")

        plans = self.load_plans()
        self.stdout.write(f"Plans: {plans} loaded")

        cars = self.load_price_list()
        self.stdout.write(f"Price list: {cars} cars loaded")

        self.stdout.write(self.style.SUCCESS("Seed complete"))

    def load_plans(self):
        rates = read_json(insurance_core.DATA_DIR / "rates.json")
        plans = read_json(insurance_core.DATA_DIR / "plans.json")["plans"]
        known_addons = set(rates["addons"])
        known_deductibles = {int(d) for d in rates["deductible_discount"]}

        for position, plan in enumerate(plans):
            unknown = set(plan["addons"]) - known_addons
            if unknown:
                raise CommandError(f"Plan {plan['code']} has add-ons missing from rates.json: {sorted(unknown)}")
            if plan["own_damage"] and plan["deductible"] not in known_deductibles:
                raise CommandError(f"Plan {plan['code']} has a deductible missing from rates.json")
            if not plan["own_damage"] and (plan["addons"] or plan["deductible"] is not None):
                raise CommandError(f"Plan {plan['code']} is third-party only, so it can't have add-ons or a deductible")

            Plan.objects.update_or_create(
                code=plan["code"],
                defaults={
                    "name": plan["name"],
                    "own_damage": plan["own_damage"],
                    "addons": plan["addons"],
                    "deductible": plan["deductible"],
                    "tags": plan["tags"],
                    "summary": plan["summary"],
                    "position": position,
                },
            )

        stale = Plan.objects.exclude(code__in=[p["code"] for p in plans])
        if stale.exists():
            # Not deleted: saved quotes may point at them.
            self.stdout.write(self.style.WARNING(f"In the database but not in plans.json: {list(stale.values_list('code', flat=True))}"))
        return len(plans)

    def load_price_list(self):
        try:
            with open(PRICE_LIST_CSV, encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
        except OSError as exc:
            raise CommandError(f"Can't read {PRICE_LIST_CSV}: {exc}") from exc

        for line, row in enumerate(rows, start=2):
            try:
                PriceListEntry.objects.update_or_create(
                    make=row["make"].strip(),
                    model=row["model"].strip(),
                    variant=row["variant"].strip(),
                    fuel=row["fuel"].strip().lower(),
                    defaults={
                        "engine_cc": int(row["engine_cc"]),
                        "ex_showroom_price": int(row["ex_showroom_price"]),
                    },
                )
            except (KeyError, ValueError, AttributeError) as exc:
                raise CommandError(f"{PRICE_LIST_CSV.name} line {line} is invalid: {exc}") from exc
        return len(rows)
