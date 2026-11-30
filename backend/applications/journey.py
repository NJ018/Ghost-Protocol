"""Where an application is in the journey, worked out from what is stored (design sections 1 and 5).

The customer API calls settle() after every upload and vehicle confirmation, and submit()
when the customer submits a quote. Both change the status only through status.move().

How the document part of the diagram is decided:

- NEEDS_CUSTOMER_ACTION: the latest invoice or ID has to be uploaded again (wrong document,
  unreadable ID), or the invoice has unreadable fields the customer hasn't typed in yet.
- VERIFIED or FLAGGED: an invoice and an ID have been read, the customer has confirmed the
  vehicle details, and the rules have run. FLAGGED when any rule found something only an
  ops reviewer can decide; those reason codes are in application.flags.
- DOCS_PENDING: anything else, such as "invoice done, ID not uploaded yet".
"""

import json
import secrets
from functools import lru_cache

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from applications import rules, status
from applications.models import Application, Document, Vehicle
from ops.models import ReviewTask

S = Application.Status

DOCUMENT_STAGE = (S.DOCS_PENDING, S.NEEDS_CUSTOMER_ACTION)  # uploads and vehicle details accepted
REUPLOAD_STAGE = (S.VERIFIED, S.FLAGGED)  # checked, no plan chosen: a new upload or new vehicle details re-open the checks
PRICING_STAGE = (S.VERIFIED, S.FLAGGED, S.QUOTED)  # recommendations, quotes and submit accepted
SUBMITTED = (S.IN_REVIEW, S.ISSUED, S.REJECTED)

ZONES_JSON = settings.BASE_DIR / "data" / "seed" / "zones.json"


# --- Zone -----------------------------------------------------------------------------------


@lru_cache
def _zone_a_cities():
    with open(ZONES_JSON, encoding="utf-8") as f:
        data = json.load(f)
    return frozenset(" ".join(city.casefold().split()) for city in data["zone_a_cities"]), data["default_zone"]


def zone_for_city(city):
    """'A' for the cities in zones.json, otherwise 'B' (A11). Case and extra spaces are ignored."""
    zone_a, default = _zone_a_cities()
    return "A" if " ".join(str(city or "").casefold().split()) in zone_a else default


# --- What is stored -------------------------------------------------------------------------


def latest_document(application, doc_type):
    return application.documents.filter(doc_type=doc_type).order_by("-created_at", "-pk").first()


def confirmed_vehicle(application):
    return Vehicle.objects.filter(application=application, confirmed_by_customer=True).first()


def vehicle_values(vehicle):
    """The confirmed vehicle as the plain dict the rules take."""
    return {
        "make": vehicle.make, "model": vehicle.model, "variant": vehicle.variant, "fuel": vehicle.fuel,
        "engine_cc": vehicle.engine_cc, "ex_showroom_price": vehicle.ex_showroom_price,
        "chassis_no": vehicle.chassis_no, "invoice_date": vehicle.invoice_date,
    }


def invoice_name(invoice, vehicle):
    """The buyer's name to compare with the ID. What the AI read clearly wins over what the
    customer typed, so the name check can't be passed by editing the confirm form. The typed
    name is used when the invoice couldn't be read (blurry, or the AI service was down)."""
    read = (invoice.extracted or {}).get("buyer_name") if invoice else None
    if read and (invoice.confidence or {}).get("buyer_name", 0) >= rules.CONFIDENCE_THRESHOLD:
        return read
    return vehicle.buyer_name


def review_problems(application, vehicle, price_list=None):
    """The ops-review problems for a confirmed vehicle, plus the name check once an ID has
    been read. An ID the AI service couldn't read has no name, which the name check treats
    as a mismatch: a reviewer then compares the two documents by eye."""
    problems = rules.run_vehicle_checks(
        vehicle_values(vehicle), vehicle.chassis_no, rules.load_price_list() if price_list is None else price_list,
    )
    id_doc = latest_document(application, Document.DocType.ID_PROOF)
    if id_doc is not None and id_doc.status != Document.Status.NEEDS_REUPLOAD:
        invoice = latest_document(application, Document.DocType.INVOICE)
        name_problem = rules.check_name_mismatch(invoice_name(invoice, vehicle), (id_doc.extracted or {}).get("full_name"))
        if name_problem:
            problems.append(name_problem)
    return [p for p in problems if not p.customer_can_fix]


# --- Moving the status ----------------------------------------------------------------------


def _needs_customer_action(invoice, id_doc, vehicle):
    if any(doc is not None and doc.status == Document.Status.NEEDS_REUPLOAD for doc in (invoice, id_doc)):
        return True
    # Read, but with fields missing: fine once the customer has typed them in and confirmed.
    if invoice is not None and invoice.status == Document.Status.EXTRACTED and vehicle is None:
        return rules.check_unreadable("invoice", invoice.extracted, invoice.confidence) is not None
    return False


def settle(application):
    """Bring a DOCS_PENDING or NEEDS_CUSTOMER_ACTION application to the status its documents
    and vehicle call for, and save its flags. Returns the review problems (with messages)."""
    if application.status not in DOCUMENT_STAGE:
        return []
    invoice = latest_document(application, Document.DocType.INVOICE)
    id_doc = latest_document(application, Document.DocType.ID_PROOF)
    vehicle = confirmed_vehicle(application)

    problems = review_problems(application, vehicle) if vehicle else []
    flags = rules.ops_flags(problems)
    if flags != application.flags:
        application.flags = flags
        application.save(update_fields=["flags", "updated_at"])

    if _needs_customer_action(invoice, id_doc, vehicle):
        target = S.NEEDS_CUSTOMER_ACTION
    elif invoice is not None and id_doc is not None and vehicle is not None:
        target = S.FLAGGED if flags else S.VERIFIED
    else:
        target = S.DOCS_PENDING

    if application.status == S.NEEDS_CUSTOMER_ACTION and target != S.NEEDS_CUSTOMER_ACTION:
        status.move(application, S.DOCS_PENDING)  # the customer re-uploaded or typed the details in
    if application.status != target:
        status.move(application, target)
    return problems


# --- Submitting -----------------------------------------------------------------------------


def new_policy_number():
    """Simulated (design section 13): FC, the year, and 8 random characters."""
    return f"FC{timezone.localdate():%Y}-{secrets.token_hex(4).upper()}"


def issue_policy(application):
    """Status ISSUED with a new policy number. Ops approval (step 11) calls this too."""
    status.move(application, S.ISSUED)
    application.policy_number = new_policy_number()
    application.save(update_fields=["policy_number", "updated_at"])


@transaction.atomic
def submit(application, quote):
    """Issue the policy when there are no flags, otherwise send the application to an ops
    reviewer. Raises status.InvalidStatusMove if the application isn't ready, or if another
    request (a double click) submitted it first; nothing is saved then."""
    if application.status in (S.VERIFIED, S.FLAGGED):
        status.move(application, S.QUOTED)  # a plan from the recommendations, chosen straight away
    if application.status != S.QUOTED:
        raise status.InvalidStatusMove(application.status, S.ISSUED, "This application can't be submitted now.")

    application.chosen_quote = quote
    application.save(update_fields=["chosen_quote", "updated_at"])
    if application.flags:
        status.move(application, S.IN_REVIEW)
        ReviewTask.objects.create(application=application, reasons=list(application.flags))
    else:
        issue_policy(application)
    return application
