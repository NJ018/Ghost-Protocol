"""Document checks (docs/design.md section 5).

One function per reason code. Each takes plain values and returns a Problem, or None
when the check passes, so they can be tested without a database or the AI service.
The run_* functions at the bottom run the checks that belong together.

Customer-fixable problems are shown straight away with a request to re-upload or retype.
Ops-review problems don't block the quote: they go into application.flags and send the
application to an ops reviewer when the customer submits.
"""

import datetime as dt
import re
import unicodedata
from dataclasses import asdict, dataclass, field

from django.utils import timezone
from rapidfuzz import fuzz

CONFIDENCE_THRESHOLD = 0.8  # design section 16: revisit after the AI evaluation
NAME_SIMILARITY_THRESHOLD = 0.90
PRICE_TOLERANCE_PERCENT = 5  # A12
NEW_CAR_MAX_DAYS = 30  # A13

WRONG_DOC_TYPE = "WRONG_DOC_TYPE"
UNREADABLE_FIELD = "UNREADABLE_FIELD"
CHASSIS_FORMAT = "CHASSIS_FORMAT"
CHASSIS_MISMATCH = "CHASSIS_MISMATCH"
NAME_MISMATCH = "NAME_MISMATCH"
UNKNOWN_MODEL = "UNKNOWN_MODEL"
PRICE_MISMATCH = "PRICE_MISMATCH"
CC_MISMATCH = "CC_MISMATCH"
NOT_NEW = "NOT_NEW"
FUTURE_INVOICE_DATE = "FUTURE_INVOICE_DATE"

CUSTOMER_FIXABLE = frozenset({WRONG_DOC_TYPE, UNREADABLE_FIELD, CHASSIS_FORMAT, CHASSIS_MISMATCH})
OPS_REVIEW = frozenset({NAME_MISMATCH, UNKNOWN_MODEL, PRICE_MISMATCH, CC_MISMATCH, NOT_NEW, FUTURE_INVOICE_DATE})

# Fields a document must give us, with enough confidence, before the other checks mean anything.
# The rest (engine_no, dealer_name, date_of_birth, id_last4) are kept if present but not required.
REQUIRED_FIELDS = {
    "invoice": ("buyer_name", "make", "model", "variant", "engine_cc", "ex_showroom_price", "chassis_no", "invoice_date"),
    "id_proof": ("full_name",),
}

# A3: 17 characters, digits and capital letters except I, O and Q
VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")

HONORIFICS = {"mr", "mrs", "ms", "miss", "dr", "shri", "smt", "kumari", "km"}


@dataclass(frozen=True)
class Problem:
    code: str
    message: str
    fields: tuple = ()
    details: dict = field(default_factory=dict)

    @property
    def customer_can_fix(self):
        return self.code in CUSTOMER_FIXABLE

    def as_dict(self):
        data = asdict(self)
        data["fields"] = list(self.fields)
        data["customer_can_fix"] = self.customer_can_fix
        return data


# --- Normalising ------------------------------------------------------------------


def normalise_chassis(value):
    """Uppercase, without spaces or dashes. Customers type it in all sorts of ways."""
    return re.sub(r"[\s-]", "", str(value or "")).upper()


def normalise_name(value):
    """Lowercase letters and spaces only, without accents or titles such as Mr or Smt."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    words = re.sub(r"[^a-z\s]", " ", text).split()
    return " ".join(w for w in words if w not in HONORIFICS)


def _normalise_text(value):
    return " ".join(str(value or "").casefold().split())


def _today():
    # The date in India (TIME_ZONE), not the server's: in Docker the clock is UTC, and an
    # invoice dated today in India would look like tomorrow's before 5:30 am IST.
    return timezone.localdate()


def _as_date(value):
    if value is None or isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        return None


# --- One check per reason code -------------------------------------------------------


def check_doc_type(expected_type, returned_type):
    """WRONG_DOC_TYPE: the AI service says the upload isn't the document we asked for."""
    if returned_type == expected_type:
        return None
    return Problem(
        WRONG_DOC_TYPE,
        f"This looks like {returned_type or 'a different document'}, not {expected_type}. Please upload the {expected_type}.",
        details={"expected": expected_type, "received": returned_type},
    )


def check_unreadable(doc_type, fields, confidence, threshold=CONFIDENCE_THRESHOLD):
    """UNREADABLE_FIELD: a required field is missing or its confidence is below the threshold."""
    unreadable = []
    for name in REQUIRED_FIELDS[doc_type]:
        value = (fields or {}).get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            unreadable.append(name)
        elif (confidence or {}).get(name, 0) < threshold:
            unreadable.append(name)
    if not unreadable:
        return None
    return Problem(
        UNREADABLE_FIELD,
        "We couldn't read some details clearly. Please check them, type them in, or upload a clearer copy.",
        fields=tuple(unreadable),
    )


def check_chassis_format(chassis_no):
    """CHASSIS_FORMAT: not 17 characters, or uses I, O or Q, or anything but letters and digits (A3)."""
    value = normalise_chassis(chassis_no)
    if VIN_PATTERN.match(value):
        return None
    if len(value) != 17:
        reason = f"it has {len(value)} characters instead of 17"
    elif set(value) & set("IOQ"):
        reason = "it contains the letter I, O or Q, which chassis numbers never use (did you mean 1 or 0?)"
    else:
        reason = "it can only contain letters and digits"
    return Problem(CHASSIS_FORMAT, f"That chassis number doesn't look right: {reason}.", fields=("chassis_no",))


def check_chassis_mismatch(typed_chassis_no, invoice_chassis_no):
    """CHASSIS_MISMATCH: the chassis number the customer typed differs from the one on the invoice."""
    if normalise_chassis(typed_chassis_no) == normalise_chassis(invoice_chassis_no):
        return None
    return Problem(
        CHASSIS_MISMATCH,
        "The chassis number you typed doesn't match the one on the invoice. Please check both.",
        fields=("chassis_no",),
    )


def name_similarity(name_a, name_b):
    """0 to 1. Word order is ignored ("Verma Rahul" matches "Rahul Verma"), but a missing
    or extra word still lowers the score, so a partial name doesn't count as a match."""
    a, b = normalise_name(name_a), normalise_name(name_b)
    if not a or not b:
        return 0.0
    return fuzz.token_sort_ratio(a, b) / 100


def check_name_mismatch(invoice_name, id_name, threshold=NAME_SIMILARITY_THRESHOLD):
    """NAME_MISMATCH: the buyer on the invoice and the name on the ID are too different."""
    score = name_similarity(invoice_name, id_name)
    if score >= threshold:
        return None
    return Problem(
        NAME_MISMATCH,
        "The name on the invoice and the name on the ID don't match closely enough. A reviewer will check this.",
        fields=("buyer_name", "full_name"),
        details={"similarity": round(score, 2)},
    )


def find_price_list_entry(vehicle, price_list):
    """The price list entry for this make, model and variant, or None.

    Matching ignores case and extra spaces. Fuel is part of what identifies a car: when the
    invoice gives one, it must match too. Without a fuel, a single candidate is accepted.
    """
    key = tuple(_normalise_text(vehicle.get(k)) for k in ("make", "model", "variant"))
    candidates = [e for e in price_list if tuple(_normalise_text(e[k]) for k in ("make", "model", "variant")) == key]
    fuel = _normalise_text(vehicle.get("fuel"))
    if fuel:
        candidates = [e for e in candidates if _normalise_text(e["fuel"]) == fuel]
    return candidates[0] if len(candidates) == 1 else None


def check_unknown_model(vehicle, entry):
    """UNKNOWN_MODEL: no price list entry was found for this car."""
    if entry is not None:
        return None
    car = " ".join(str(vehicle.get(k) or "") for k in ("make", "model", "variant", "fuel")).strip()
    return Problem(
        UNKNOWN_MODEL,
        f"We couldn't find {car or 'this car'} in our price list. A reviewer will check it.",
        fields=("make", "model", "variant"),
    )


def check_price_mismatch(ex_showroom_price, entry, tolerance_percent=PRICE_TOLERANCE_PERCENT):
    """PRICE_MISMATCH: the invoice price is more than 5% away from the price list (A12).
    Exactly 5% passes. Skipped when the car isn't on the price list (UNKNOWN_MODEL covers that)."""
    if entry is None or ex_showroom_price is None:
        return None
    list_price = entry["ex_showroom_price"]
    if abs(ex_showroom_price - list_price) * 100 <= list_price * tolerance_percent:
        return None
    return Problem(
        PRICE_MISMATCH,
        "The ex-showroom price on the invoice is quite different from our price list. A reviewer will check it.",
        fields=("ex_showroom_price",),
        details={
            "invoice_price": ex_showroom_price,
            "list_price": list_price,
            "difference_percent": round((ex_showroom_price - list_price) * 100 / list_price, 1),
        },
    )


def check_cc_mismatch(engine_cc, entry):
    """CC_MISMATCH: the engine cc on the invoice differs from the price list."""
    if entry is None or engine_cc is None or engine_cc == entry["engine_cc"]:
        return None
    return Problem(
        CC_MISMATCH,
        "The engine size on the invoice doesn't match our price list. A reviewer will check it.",
        fields=("engine_cc",),
        details={"invoice_cc": engine_cc, "list_cc": entry["engine_cc"]},
    )


def check_not_new(invoice_date, today=None, max_days=NEW_CAR_MAX_DAYS):
    """NOT_NEW: the invoice is more than 30 days old (A13). Day 30 still counts as new."""
    invoice_date = _as_date(invoice_date)
    if invoice_date is None:
        return None  # a missing or unreadable date is UNREADABLE_FIELD's job
    age = ((today or _today()) - invoice_date).days
    if age < 0 or age <= max_days:  # a future date is FUTURE_INVOICE_DATE's job
        return None
    return Problem(
        NOT_NEW,
        f"The invoice is {age} days old. Version 1 covers cars bought in the last {max_days} days, so a reviewer will check it.",
        fields=("invoice_date",),
        details={"age_days": age},
    )


def check_future_invoice_date(invoice_date, today=None):
    """FUTURE_INVOICE_DATE: the invoice is dated after today. Either a misread or an invoice
    that can't be genuine yet, so it doesn't block the quote but a reviewer checks it."""
    invoice_date = _as_date(invoice_date)
    today = today or _today()
    if invoice_date is None or invoice_date <= today:
        return None
    return Problem(
        FUTURE_INVOICE_DATE,
        "The invoice date is in the future. A reviewer will check it.",
        fields=("invoice_date",),
        details={"invoice_date": invoice_date.isoformat(), "days_ahead": (invoice_date - today).days},
    )


# --- Running the checks that belong together ----------------------------------------


def run_extraction_checks(expected_type, result, threshold=CONFIDENCE_THRESHOLD):
    """After the AI service reads an upload. A wrong document makes the field check pointless."""
    wrong = check_doc_type(expected_type, result.get("doc_type"))
    if wrong:
        return [wrong]
    unreadable = check_unreadable(expected_type, result.get("fields"), result.get("confidence"), threshold)
    return [unreadable] if unreadable else []


def run_vehicle_checks(vehicle, typed_chassis_no, price_list, today=None):
    """After the customer confirms the vehicle fields and types the chassis number.

    vehicle: the confirmed invoice fields (make, model, variant, fuel, engine_cc,
             ex_showroom_price, chassis_no, invoice_date)
    price_list: dicts with make, model, variant, fuel, engine_cc, ex_showroom_price
    """
    entry = find_price_list_entry(vehicle, price_list)
    checks = [
        check_chassis_format(typed_chassis_no),
        check_chassis_mismatch(typed_chassis_no, vehicle.get("chassis_no")),
        check_unknown_model(vehicle, entry),
        check_price_mismatch(vehicle.get("ex_showroom_price"), entry),
        check_cc_mismatch(vehicle.get("engine_cc"), entry),
        check_not_new(vehicle.get("invoice_date"), today),
        check_future_invoice_date(vehicle.get("invoice_date"), today),
    ]
    return [p for p in checks if p]


def customer_fixes(problems):
    return [p for p in problems if p.customer_can_fix]


def ops_flags(problems):
    """Reason codes for application.flags, without repeats, in a fixed order."""
    return sorted({p.code for p in problems if not p.customer_can_fix})


def load_price_list():
    """The price list from the database, as the plain dicts the checks take."""
    from applications.models import PriceListEntry

    return list(PriceListEntry.objects.values("make", "model", "variant", "fuel", "engine_cc", "ex_showroom_price"))
