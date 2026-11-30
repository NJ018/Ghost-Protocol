"""Document checks from docs/design.md section 5: a pass and a fail for every reason code,
plus the out-of-path cases from section 12 that the rules catch."""

import datetime as dt

import pytest
from django.core.management import call_command

from applications import rules

TODAY = dt.date(2026, 11, 30)

VELORA_LIST = {"make": "Velora", "model": "Hatch", "variant": "1.2 VX", "fuel": "petrol",
               "engine_cc": 1197, "ex_showroom_price": 800000}
PRICE_LIST = [
    VELORA_LIST,
    {"make": "Velora", "model": "Hatch", "variant": "1.0 LX", "fuel": "petrol", "engine_cc": 998, "ex_showroom_price": 620000},
]

CHASSIS = "MA3EWDE1S00123456"

# The invoice from docs/ai-service.md, as the customer confirmed it
VEHICLE = {
    "make": "Velora", "model": "Hatch", "variant": "1.2 VX", "fuel": "petrol", "engine_cc": 1197,
    "ex_showroom_price": 800000, "chassis_no": CHASSIS, "invoice_date": "2026-11-20",
}

INVOICE_FIELDS = dict(VEHICLE, buyer_name="Rahul Verma", engine_no="K12NP123456", dealer_name="Sunrise Motors")
HIGH = {name: 0.95 for name in INVOICE_FIELDS}


def codes(problems):
    return [p.code for p in problems]


# --- WRONG_DOC_TYPE -----------------------------------------------------------------

def test_doc_type_matches():
    assert rules.check_doc_type("invoice", "invoice") is None


def test_id_uploaded_in_place_of_invoice():
    problem = rules.check_doc_type("invoice", "id_proof")
    assert problem.code == "WRONG_DOC_TYPE"
    assert problem.customer_can_fix
    assert problem.details == {"expected": "invoice", "received": "id_proof"}


def test_wrong_document_skips_the_field_check():
    result = {"doc_type": "id_proof", "fields": {"full_name": "Rahul Verma"}, "confidence": {"full_name": 0.9}}
    assert codes(rules.run_extraction_checks("invoice", result)) == ["WRONG_DOC_TYPE"]


# --- UNREADABLE_FIELD ---------------------------------------------------------------

def test_clear_invoice_is_readable():
    assert rules.check_unreadable("invoice", INVOICE_FIELDS, HIGH) is None


def test_blurry_invoice_where_the_price_cant_be_read():
    fields = dict(INVOICE_FIELDS, ex_showroom_price=None)
    confidence = dict(HIGH, ex_showroom_price=0)
    problem = rules.check_unreadable("invoice", fields, confidence)
    assert problem.code == "UNREADABLE_FIELD"
    assert problem.fields == ("ex_showroom_price",)


def test_low_confidence_counts_as_unreadable_but_the_threshold_itself_passes():
    assert rules.check_unreadable("invoice", INVOICE_FIELDS, dict(HIGH, chassis_no=0.8)) is None
    problem = rules.check_unreadable("invoice", INVOICE_FIELDS, dict(HIGH, chassis_no=0.79))
    assert problem.fields == ("chassis_no",)


def test_missing_confidence_or_blank_text_is_unreadable():
    confidence = {k: v for k, v in HIGH.items() if k != "make"}
    fields = dict(INVOICE_FIELDS, variant="  ")
    assert set(rules.check_unreadable("invoice", fields, confidence).fields) == {"make", "variant"}


def test_optional_fields_can_be_missing():
    fields = dict(INVOICE_FIELDS, engine_no=None, dealer_name=None)
    assert rules.check_unreadable("invoice", fields, dict(HIGH, engine_no=0, dealer_name=0)) is None


def test_id_needs_only_the_name():
    assert rules.check_unreadable("id_proof", {"full_name": "Rahul Verma", "id_last4": None},
                                  {"full_name": 0.9, "id_last4": 0}) is None
    assert rules.check_unreadable("id_proof", {"full_name": None}, {"full_name": 0}).code == "UNREADABLE_FIELD"


# --- CHASSIS_FORMAT -----------------------------------------------------------------

@pytest.mark.parametrize("typed", [CHASSIS, "ma3ewde1s00123456", "MA3 EWDE1S 00123456", "MA3-EWDE1S-00123456"])
def test_valid_chassis_numbers(typed):
    assert rules.check_chassis_format(typed) is None


def test_chassis_with_the_letter_o():
    problem = rules.check_chassis_format("MA3EWDE1SO0123456")
    assert problem.code == "CHASSIS_FORMAT"
    assert "I, O or Q" in problem.message
    assert problem.customer_can_fix


@pytest.mark.parametrize("typed", ["MA3EWDE1S0012345", "MA3EWDE1S001234567", "MA3EWDE1S0012345*", "", None])
def test_wrong_length_or_characters(typed):
    assert rules.check_chassis_format(typed).code == "CHASSIS_FORMAT"


# --- CHASSIS_MISMATCH ---------------------------------------------------------------

def test_typed_chassis_matches_invoice_ignoring_case_and_spaces():
    assert rules.check_chassis_mismatch("ma3ewde1s 00123456", CHASSIS) is None


def test_typed_chassis_differs_from_invoice():
    problem = rules.check_chassis_mismatch("MA3EWDE1S00123457", CHASSIS)
    assert problem.code == "CHASSIS_MISMATCH"
    assert problem.customer_can_fix


# --- NAME_MISMATCH ------------------------------------------------------------------

@pytest.mark.parametrize(
    ("invoice_name", "id_name"),
    [
        ("Rahul Verma", "Rahul Verma"),
        ("RAHUL VERMA", "rahul verma"),
        ("Verma Rahul", "Rahul Verma"),  # word order
        ("Mr. Rahul Verma", "Rahul Verma"),  # title
        ("Rahul Verma", "Rahul Varma"),  # one letter, 0.91
    ],
)
def test_names_that_match(invoice_name, id_name):
    assert rules.check_name_mismatch(invoice_name, id_name) is None


@pytest.mark.parametrize(
    ("invoice_name", "id_name"),
    [
        ("Rahul Verma", "Rahul Sharma"),
        ("Priya Singh", "Priya"),  # a partial name isn't a match
        ("Rahul Kumar Verma", "Rahul Verma"),  # a reviewer decides on middle names
        ("Rahul Verma", ""),
    ],
)
def test_names_that_go_to_ops(invoice_name, id_name):
    problem = rules.check_name_mismatch(invoice_name, id_name)
    assert problem.code == "NAME_MISMATCH"
    assert not problem.customer_can_fix
    assert problem.details["similarity"] < 0.90


# --- UNKNOWN_MODEL ------------------------------------------------------------------

def test_model_on_the_price_list_ignoring_case_and_spaces():
    vehicle = dict(VEHICLE, make="VELORA", model=" hatch ", variant="1.2  VX")
    assert rules.find_price_list_entry(vehicle, PRICE_LIST) == VELORA_LIST
    assert rules.check_unknown_model(vehicle, VELORA_LIST) is None


def test_model_not_in_the_price_list():
    vehicle = dict(VEHICLE, model="Hatch Turbo")
    entry = rules.find_price_list_entry(vehicle, PRICE_LIST)
    assert entry is None
    problem = rules.check_unknown_model(vehicle, entry)
    assert problem.code == "UNKNOWN_MODEL"
    assert not problem.customer_can_fix


def test_fuel_is_part_of_the_match():
    assert rules.find_price_list_entry(dict(VEHICLE, fuel="diesel"), PRICE_LIST) is None
    assert rules.find_price_list_entry(dict(VEHICLE, fuel=None), PRICE_LIST) == VELORA_LIST


# --- PRICE_MISMATCH -----------------------------------------------------------------

@pytest.mark.parametrize("invoice_price", [800000, 840000, 760000])  # equal, +5%, -5%
def test_price_within_five_percent(invoice_price):
    assert rules.check_price_mismatch(invoice_price, VELORA_LIST) is None


def test_price_eight_percent_above_the_price_list():
    problem = rules.check_price_mismatch(864000, VELORA_LIST)
    assert problem.code == "PRICE_MISMATCH"
    assert problem.details == {"invoice_price": 864000, "list_price": 800000, "difference_percent": 8.0}


def test_price_just_over_five_percent_below():
    assert rules.check_price_mismatch(759999, VELORA_LIST).code == "PRICE_MISMATCH"


def test_price_check_is_skipped_for_unknown_models():
    assert rules.check_price_mismatch(864000, None) is None


# --- CC_MISMATCH --------------------------------------------------------------------

def test_cc_matches():
    assert rules.check_cc_mismatch(1197, VELORA_LIST) is None


def test_cc_differs():
    problem = rules.check_cc_mismatch(1199, VELORA_LIST)
    assert problem.code == "CC_MISMATCH"
    assert problem.details == {"invoice_cc": 1199, "list_cc": 1197}


# --- NOT_NEW ------------------------------------------------------------------------

@pytest.mark.parametrize("invoice_date", ["2026-11-30", "2026-11-20", "2026-10-31", dt.date(2026, 10, 31)])
def test_invoice_up_to_30_days_old(invoice_date):
    assert rules.check_not_new(invoice_date, TODAY) is None


def test_invoice_45_days_old():
    problem = rules.check_not_new("2026-10-16", TODAY)
    assert problem.code == "NOT_NEW"
    assert problem.details == {"age_days": 45}
    assert not problem.customer_can_fix


def test_invoice_31_days_old():
    assert rules.check_not_new("2026-10-30", TODAY).code == "NOT_NEW"


def test_unreadable_date_is_left_to_the_field_check():
    assert rules.check_not_new("20th Nov", TODAY) is None


# --- FUTURE_INVOICE_DATE ----------------------------------------------------------

@pytest.mark.parametrize("invoice_date", ["2026-11-30", "2026-11-29"])
def test_invoice_dated_today_or_earlier(invoice_date):
    assert rules.check_future_invoice_date(invoice_date, TODAY) is None


def test_invoice_dated_in_the_future_goes_to_ops():
    problem = rules.check_future_invoice_date("2026-12-02", TODAY)
    assert problem.code == "FUTURE_INVOICE_DATE"
    assert not problem.customer_can_fix
    assert problem.details == {"invoice_date": "2026-12-02", "days_ahead": 2}
    assert rules.check_not_new("2026-12-02", TODAY) is None  # only one code for it


def test_future_invoice_is_flagged_in_the_vehicle_checks():
    problems = rules.run_vehicle_checks(dict(VEHICLE, invoice_date="2026-12-01"), CHASSIS, PRICE_LIST, TODAY)
    assert rules.ops_flags(problems) == ["FUTURE_INVOICE_DATE"]


def test_today_is_the_date_in_india(settings):
    # 1 Dec 00:30 IST is still 30 Nov in UTC; an invoice dated 1 Dec must pass
    import datetime as _dt
    from unittest import mock

    from django.utils import timezone

    utc_now = _dt.datetime(2026, 11, 30, 19, 0, tzinfo=_dt.UTC)
    with mock.patch.object(timezone, "now", return_value=utc_now):
        assert rules.check_future_invoice_date("2026-12-01") is None
        assert rules.check_future_invoice_date("2026-12-02").code == "FUTURE_INVOICE_DATE"


# --- Running the checks together ----------------------------------------------------

def test_clean_vehicle_passes_every_check():
    assert rules.run_vehicle_checks(VEHICLE, CHASSIS, PRICE_LIST, TODAY) == []


def test_vehicle_with_several_problems():
    vehicle = dict(VEHICLE, ex_showroom_price=864000, engine_cc=1199, invoice_date="2026-10-16")
    problems = rules.run_vehicle_checks(vehicle, "MA3EWDE1SO0123456", PRICE_LIST, TODAY)
    assert codes(problems) == ["CHASSIS_FORMAT", "CHASSIS_MISMATCH", "PRICE_MISMATCH", "CC_MISMATCH", "NOT_NEW"]
    assert codes(rules.customer_fixes(problems)) == ["CHASSIS_FORMAT", "CHASSIS_MISMATCH"]
    assert rules.ops_flags(problems) == ["CC_MISMATCH", "NOT_NEW", "PRICE_MISMATCH"]


def test_ops_flags_have_no_repeats():
    problem = rules.check_name_mismatch("Rahul Verma", "Rahul Sharma")
    assert rules.ops_flags([problem, problem]) == ["NAME_MISMATCH"]


def test_every_reason_code_is_either_fixable_or_ops():
    assert rules.CUSTOMER_FIXABLE.isdisjoint(rules.OPS_REVIEW)
    assert len(rules.CUSTOMER_FIXABLE | rules.OPS_REVIEW) == 10


def test_problem_as_dict_for_the_api():
    data = rules.check_chassis_format("MA3EWDE1SO0123456").as_dict()
    assert data["code"] == "CHASSIS_FORMAT"
    assert data["fields"] == ["chassis_no"]
    assert data["customer_can_fix"] is True


@pytest.mark.django_db
def test_seeded_price_list_has_the_worked_example_car():
    call_command("seed", verbosity=0)
    entry = rules.find_price_list_entry(VEHICLE, rules.load_price_list())
    assert entry == VELORA_LIST
