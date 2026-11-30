"""What the ops reviewer sees (design section 9, "Human review points", point 4).

The review screen shows the document images, the values the AI read next to what the customer
confirmed, what each check compared and against what, and the reason codes. The checks are
run again here with the same functions as backend/applications/rules.py, so the screen can't
disagree with the rules that flagged the application.
"""

from django.utils import timezone

from applications import rules
from applications.documents import cut_id_number
from applications.models import Document, Vehicle

INVOICE_LABELS = {
    "buyer_name": "Buyer name",
    "make": "Make",
    "model": "Model",
    "variant": "Variant",
    "fuel": "Fuel",
    "engine_cc": "Engine (cc)",
    "ex_showroom_price": "Ex-showroom price",
    "chassis_no": "Chassis number",
    "engine_no": "Engine number",
    "invoice_date": "Invoice date",
    "dealer_name": "Dealer",
}

PASS, FLAG, NOT_CHECKED = "pass", "flag", "not_checked"


def latest_document(application, doc_type):
    return application.documents.filter(doc_type=doc_type).order_by("-created_at", "-pk").first()


def vehicle_of(application):
    try:
        return application.vehicle
    except Vehicle.DoesNotExist:
        return None


def file_type(document):
    return document.file_path.rsplit(".", 1)[-1].lower()


def document_summary(document):
    if document is None:
        return None
    return {
        "id": document.pk,
        "status": document.status,
        "file_type": file_type(document),  # 'jpg', 'png' or 'pdf': how the screen shows it
        "created_at": document.created_at,
    }


def _vehicle_values(vehicle):
    values = {name: getattr(vehicle, name) for name in INVOICE_LABELS if name != "buyer_name"}
    if values.get("invoice_date"):
        values["invoice_date"] = values["invoice_date"].isoformat()
    return values


def invoice_fields(invoice, vehicle):
    """Each invoice field: what the AI read, its confidence, and what the customer confirmed."""
    read = (invoice.extracted or {}) if invoice else {}
    confidence = (invoice.confidence or {}) if invoice else {}
    confirmed = _vehicle_values(vehicle) if vehicle else {}
    rows = []
    for name, label in INVOICE_LABELS.items():
        row = {
            "name": name,
            "label": label,
            "read": read.get(name),
            "confidence": confidence.get(name),
            # The buyer name isn't on the vehicle: the invoice's own value is what was used.
            "confirmed": read.get(name) if name == "buyer_name" else confirmed.get(name),
        }
        row["changed_by_customer"] = (
            bool(invoice) and invoice.status != Document.Status.MANUAL_ENTRY and name != "buyer_name"
            and vehicle is not None and _differs(row["read"], row["confirmed"])
        )
        rows.append(row)
    return rows


def _differs(a, b):
    def norm(value):
        return " ".join(str(value).casefold().split()) if value is not None else ""
    return norm(a) != norm(b)


def _check(check, value, against, problem, note=""):
    return {
        "check": check,
        "value": value,
        "against": against,
        "result": FLAG if problem else PASS,
        "code": problem.code if problem else None,
        "note": problem.message if problem else note,
    }


def _not_checked(check, note):
    return {"check": check, "value": None, "against": None, "result": NOT_CHECKED, "code": None, "note": note}


def checks(invoice, id_proof, vehicle, price_list=None):
    """What each value was compared against, and whether it passed."""
    rows = []
    buyer = (invoice.extracted or {}).get("buyer_name") if invoice else None
    id_name = (id_proof.extracted or {}).get("full_name") if id_proof else None
    if not buyer or not id_name:
        rows.append(_not_checked(
            "Name on invoice and ID",
            "The ID couldn't be read by the AI. Compare the name on the ID image with the invoice by hand."
            if buyer else "The invoice buyer name is missing. Check both images by hand.",
        ))
    else:
        score = round(rules.name_similarity(buyer, id_name), 2)
        rows.append(_check(
            "Name on invoice and ID", buyer, id_name, rules.check_name_mismatch(buyer, id_name),
            note=f"Similarity {score:.2f} (0.90 needed)",
        ) | {"similarity": score})

    if vehicle is None:
        rows.append(_not_checked("Car and price list", "The customer hasn't confirmed the car's details."))
        return rows

    values = _vehicle_values(vehicle)
    entry = rules.find_price_list_entry(values, rules.load_price_list() if price_list is None else price_list)
    car = " ".join(str(values.get(k) or "") for k in ("make", "model", "variant", "fuel")).strip()
    listed = " ".join(str(entry[k]) for k in ("make", "model", "variant", "fuel")) if entry else "Not in the price list"
    rows.append(_check("Car is in the price list", car, listed, rules.check_unknown_model(values, entry)))
    if entry:
        rows.append(_check(
            "Ex-showroom price", values["ex_showroom_price"], entry["ex_showroom_price"],
            rules.check_price_mismatch(values["ex_showroom_price"], entry), note="Within 5% of the price list",
        ))
        rows.append(_check("Engine size (cc)", values["engine_cc"], entry["engine_cc"],
                           rules.check_cc_mismatch(values["engine_cc"], entry)))

    today = timezone.localdate()
    invoice_date = vehicle.invoice_date
    if invoice_date is None:
        rows.append(_not_checked("Invoice date", "No invoice date was confirmed."))
    else:
        age = (today - invoice_date).days
        problem = rules.check_future_invoice_date(invoice_date, today) or rules.check_not_new(invoice_date, today)
        rows.append(_check(
            "Invoice date", invoice_date.isoformat(), f"Today, {today.isoformat()}", problem,
            note=f"{age} days old (30 or fewer counts as new)",
        ))
    return rows


def quote_summary(quote):
    if quote is None:
        return None
    return {
        "id": quote.pk,
        "plan_code": quote.plan_code,
        "plan_name": quote.plan.name if quote.plan else "Custom plan",
        "idv": quote.idv,
        "total": quote.total,
        "breakdown": quote.breakdown,
    }


def submitted_quote(application):
    """The quote the customer submitted, or their latest one if step 8 didn't record it."""
    return application.submitted_quote or application.quotes.select_related("plan").first()


def car_name(vehicle):
    if vehicle is None:
        return None
    return f"{vehicle.make} {vehicle.model} {vehicle.variant}".strip()


def open_review_task(application):
    """The undecided review task, if any. Step 8 creates it when the customer submits."""
    return application.review_tasks.filter(decision="").order_by("-created_at").first()


def queue_item(application):
    task = open_review_task(application)
    quote = submitted_quote(application)
    return {
        "id": application.pk,
        "customer_name": application.customer.name,
        "car": car_name(vehicle_of(application)),
        "reasons": task.reasons if task and task.reasons else application.flags,
        "in_review_since": task.created_at if task else application.updated_at,
        "plan_name": quote_summary(quote)["plan_name"] if quote else None,
        "total": quote.total if quote else None,
    }


def application_detail(application):
    invoice = latest_document(application, Document.DocType.INVOICE)
    id_proof = latest_document(application, Document.DocType.ID_PROOF)
    vehicle = vehicle_of(application)
    task = open_review_task(application)
    customer = application.customer
    id_read = (id_proof.extracted or {}) if id_proof else {}
    return {
        "id": application.pk,
        "status": application.status,
        "flags": application.flags,
        "created_at": application.created_at,
        "policy_number": application.policy_number,
        "customer": {
            "name": customer.name, "phone": customer.phone, "email": customer.email,
            "city": customer.city, "zone": customer.zone,
        },
        "review": {"id": task.pk, "reasons": task.reasons, "created_at": task.created_at} if task else None,
        "documents": {"invoice": document_summary(invoice), "id_proof": document_summary(id_proof)},
        "invoice_fields": invoice_fields(invoice, vehicle),
        "id_fields": {
            "full_name": id_read.get("full_name"),
            "date_of_birth": id_read.get("date_of_birth"),
            # Stored as 4 digits already (documents.cut_id_number); cut again so this view can't leak more.
            "id_last4": cut_id_number(id_read.get("id_last4")),
            "confidence": (id_proof.confidence or {}) if id_proof else {},
        },
        "checks": checks(invoice, id_proof, vehicle),
        "quote": quote_summary(submitted_quote(application)),
    }
