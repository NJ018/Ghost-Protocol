"""Premium calculator (docs/design.md section 6).

Pure functions: plain values in, plain values out. Rates come from data/rates.json.
Money is whole rupees. Every line is rounded half up to the nearest rupee before
it is added, so the figures match the worked example in the design exactly.
Decimal is used instead of float so 7,60,000 x 2.6% is 19,760 and not 19,760.000000000004.
"""

import json
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from insurance_core import DATA_DIR

LEGAL_MINIMUM = "legal_minimum"
MY_CAR_TOO = "my_car_too"
COVER_LEVELS = (LEGAL_MINIMUM, MY_CAR_TOO)
ZONES = ("A", "B")


class PricingError(ValueError):
    """A configuration the calculator refuses to price. `code` is stable for the API and tests."""

    code = "PRICING_ERROR"


class CoverageOutOfBand(PricingError):
    code = "COVERAGE_OUT_OF_BAND"

    def __init__(self, coverage_amount, band):
        self.coverage_amount = coverage_amount
        self.min = band["min"]
        self.max = band["max"]
        super().__init__(
            f"Coverage amount {coverage_amount} is outside the allowed range {self.min} to {self.max}"
        )


class AddonNeedsOwnDamage(PricingError):
    code = "ADDON_NEEDS_OWN_DAMAGE"

    def __init__(self, addon_codes):
        self.addons = list(addon_codes)
        super().__init__(
            f"{', '.join(self.addons)} need own-damage cover and can't be added to a third-party-only plan"
        )


@lru_cache
def load_rates():
    with open(DATA_DIR / "rates.json", encoding="utf-8") as f:
        return json.load(f)


def _rupees(value):
    """Round a Decimal to the nearest whole rupee, halves up."""
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _rate(value):
    # str() first, so 0.026 becomes exactly Decimal("0.026")
    return Decimal(str(value))


def standard_idv(ex_showroom):
    """Ex-showroom price minus 5% for a new car (A6), in whole rupees."""
    if not isinstance(ex_showroom, int) or ex_showroom <= 0:
        raise PricingError("ex_showroom must be a positive whole number of rupees")
    return _rupees(Decimal(ex_showroom) * _rate(load_rates()["standard_idv_factor"]))


def idv_band(std_idv):
    """The coverage amounts a customer may choose: 90% to 110% of the standard IDV (A7)."""
    band = load_rates()["idv_band"]
    return {
        "min": _rupees(Decimal(std_idv) * _rate(band["min"])),
        "max": _rupees(Decimal(std_idv) * _rate(band["max"])),
    }


def cc_band(engine_cc):
    """The rate band code for an engine size, such as '1001_1500'."""
    if not isinstance(engine_cc, int) or engine_cc <= 0:
        raise PricingError("engine_cc must be a positive whole number")
    for band in load_rates()["cc_bands"]:
        if band["min_cc"] <= engine_cc and (band["max_cc"] is None or engine_cc <= band["max_cc"]):
            return band["code"]
    raise PricingError(f"No cc band for {engine_cc}cc")


def plan_config(plan, coverage_amount=None):
    """Turn a catalogue plan from plans.json into a config that price() takes."""
    return {
        "cover_level": MY_CAR_TOO if plan["own_damage"] else LEGAL_MINIMUM,
        "coverage_amount": coverage_amount,
        "addons": list(plan["addons"]),
        "deductible": plan["deductible"] or 0,
    }


def price(config, car, zone):
    """Price one configuration for one car.

    config: {"cover_level": "legal_minimum" | "my_car_too",
             "coverage_amount": rupees or None (None means the standard IDV),
             "addons": ["ZD", "EP", "RTI", "RSA"] (any subset),
             "deductible": 0 | 2500 | 5000}
    car:    {"engine_cc": int, "ex_showroom_price": int}
    zone:   "A" or "B"

    Returns a dict of plain values, safe to store as JSON: the IDV used, every line
    of the breakdown, net, GST and total. Raises a PricingError subclass for any
    configuration we don't sell.
    """
    rates = load_rates()

    cover_level = config.get("cover_level")
    if cover_level not in COVER_LEVELS:
        raise PricingError(f"cover_level must be one of {', '.join(COVER_LEVELS)}")
    if zone not in ZONES:
        raise PricingError("zone must be 'A' or 'B'")

    band_code = cc_band(car["engine_cc"])
    std_idv = standard_idv(car["ex_showroom_price"])
    allowed = idv_band(std_idv)

    idv = config.get("coverage_amount")
    if idv is None:
        idv = std_idv
    if not isinstance(idv, int):
        raise PricingError("coverage_amount must be a whole number of rupees")
    if not allowed["min"] <= idv <= allowed["max"]:
        raise CoverageOutOfBand(idv, allowed)

    addons = list(dict.fromkeys(config.get("addons") or []))  # drop repeats, keep order
    unknown = [code for code in addons if code not in rates["addons"]]
    if unknown:
        raise PricingError(f"Unknown add-on: {', '.join(unknown)}")

    deductible = config.get("deductible") or 0
    if str(deductible) not in rates["deductible_discount"]:
        allowed_deductibles = ", ".join(rates["deductible_discount"])
        raise PricingError(f"deductible must be one of {allowed_deductibles}")

    own_damage = cover_level == MY_CAR_TOO
    if not own_damage:
        needs_od = [code for code in addons if rates["addons"][code]["needs_own_damage"]]
        if needs_od:
            raise AddonNeedsOwnDamage(needs_od)
        if deductible:
            raise PricingError("A third-party-only plan has no deductible")

    lines = []
    if own_damage:
        od = _rupees(Decimal(idv) * _rate(rates["own_damage_rate"][band_code][zone]))
        lines.append({"code": "OWN_DAMAGE", "label": "Own damage, 1 year", "amount": od})
        discount = _rate(rates["deductible_discount"][str(deductible)])
        if discount:
            lines.append({
                "code": "DEDUCTIBLE_DISCOUNT",
                "label": f"Discount for a Rs {deductible:,} deductible",
                "amount": -_rupees(Decimal(od) * discount),
            })

    lines.append({"code": "THIRD_PARTY", "label": "Third party, 3 years", "amount": rates["third_party_3yr"][band_code]})
    lines.append({"code": "PA_COVER", "label": "Personal accident cover", "amount": rates["pa_cover"]})

    for code in addons:
        addon = rates["addons"][code]
        if addon["kind"] == "flat":
            amount = addon["amount"]
        else:
            amount = _rupees(Decimal(idv) * _rate(addon["rate"]))
        lines.append({"code": f"ADDON:{code}", "label": addon["name"], "amount": amount})

    net = sum(line["amount"] for line in lines)
    gst = _rupees(Decimal(net) * _rate(rates["gst_rate"]))

    return {
        "cover_level": cover_level,
        "zone": zone,
        "cc_band": band_code,
        "standard_idv": std_idv,
        "idv_band": allowed,
        "idv": idv,
        "addons": addons,
        "deductible": deductible if own_damage else None,
        "lines": lines,
        "net": net,
        "gst": gst,
        "total": net + gst,
    }
