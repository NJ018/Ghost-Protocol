"""The customer API (docs/design.md section 4, docs/auth.md "What each role can do").

Every customer view uses IsCustomer and loads the application through own_application(),
which filters by owner: someone else's application is a 404, never a 403, so a customer
can't find out which IDs exist.

Status codes: 400 for a bad body or a configuration we don't sell, 403 when not logged in
or not a customer, 404 for an application or document that isn't yours, 409 when the
application's status doesn't allow the action (for example an upload after submitting).
"""

import mimetypes

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, Http404
from insurance_core import pricing, recommend
from rest_framework import status as http
from rest_framework.decorators import api_view, permission_classes
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from accounts import audit
from accounts.permissions import IsCustomer

from . import documents, journey, rules, status
from .models import Application, Document, Plan, Preferences, Quote, Vehicle
from .serializers import (
    CUSTOM, DetailsSerializer, EmptySerializer, PlanSerializer, PreferencesSerializer, QuoteSerializer,
    SubmitSerializer, UploadSerializer, VehicleSerializer, application_data, document_data, quote_data,
)

S = Application.Status


@api_view(["GET"])
def plans(request):
    """The plan catalogue. Any logged-in user (DRF default: IsAuthenticated)."""
    return Response(PlanSerializer(Plan.objects.all(), many=True).data)


# --- Helpers --------------------------------------------------------------------------------


def own_application(request, application_id):
    return get_object_or_404(Application.objects.filter(customer__user=request.user), pk=application_id)


def wrong_status(application, action):
    return Response(
        {"detail": f"You can't {action} while the application is {application.status}.", "status": application.status},
        status=http.HTTP_409_CONFLICT,
    )


def conflict(exc):
    return Response({"detail": str(exc)}, status=http.HTTP_409_CONFLICT)


def pricing_error(exc):
    """400 with a message the customer can act on, and the allowed range for the coverage amount."""
    body = {"detail": str(exc), "code": exc.code}
    if isinstance(exc, pricing.CoverageOutOfBand):
        body.update(detail=f"coverage_amount must be between {exc.min} and {exc.max}", min=exc.min, max=exc.max)
    return Response(body, status=http.HTTP_400_BAD_REQUEST)


def car_and_zone(application):
    vehicle = application.vehicle
    car = {"engine_cc": vehicle.engine_cc, "ex_showroom_price": vehicle.ex_showroom_price}
    return car, application.customer.zone


def stored_keys(application):
    preferences = Preferences.objects.filter(application=application).first()
    return dict(preferences.keys) if preferences else {}


def catalogue():
    """The plans as recommend() takes them, from the seeded table, so every quote's plan exists."""
    return list(Plan.objects.values("code", "name", "own_damage", "addons", "deductible", "tags", "summary"))


def save_quote(application, plan_code, config, priced):
    return Quote.objects.create(
        application=application,
        plan_id=None if plan_code == CUSTOM else plan_code,
        config=config,
        idv=priced["idv"],
        breakdown=priced,
        total=priced["total"],
    )


# --- Screen 1: details ----------------------------------------------------------------------


@api_view(["POST"])
@permission_classes([IsCustomer])
def create_application(request):
    """Body {"name", "email", "city"}. Saves the details, sets the zone from the city and
    starts an application in DOCS_PENDING. 201 with the application."""
    serializer = DetailsSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    details = serializer.validated_data
    customer = request.user.customer
    with transaction.atomic():
        customer.name = details["name"].strip()
        customer.email = details["email"]
        customer.city = details["city"].strip()
        customer.zone = journey.zone_for_city(customer.city)
        customer.save(update_fields=["name", "email", "city", "zone"])
        application = Application.objects.create(customer=customer)
        status.move(application, S.DOCS_PENDING)  # details saved
    return Response(application_data(application), status=http.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([IsCustomer])
def application_detail(request, application_id):
    """The full state of one of the customer's applications."""
    return Response(application_data(own_application(request, application_id)))


# --- Screens 2 and 3: documents and vehicle -------------------------------------------------


@api_view(["POST"])
@permission_classes([IsCustomer])
def upload_document(request, application_id):
    """?type=invoice or ?type=id_proof, multipart body with "file". Reads it with the AI
    service and runs the upload checks. 201 with:
      document      the saved document: extracted fields and a confidence for each
      problems      what the customer has to fix (WRONG_DOC_TYPE, UNREADABLE_FIELD)
      manual_entry  true when the AI service failed: show the empty form
      application   the application, with its new status
    """
    application = own_application(request, application_id)
    doc_type = request.query_params.get("type")
    if doc_type not in Document.DocType.values:
        return Response({"detail": "type must be invoice or id_proof"}, status=http.HTTP_400_BAD_REQUEST)
    if application.status not in journey.DOCUMENT_STAGE + journey.REUPLOAD_STAGE:
        return wrong_status(application, "upload documents")
    serializer = UploadSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if application.status in journey.REUPLOAD_STAGE:
        # Checked but no plan chosen yet: a new document re-opens the checks, so a wrong ID
        # can be replaced, and a replaced document is never used unchecked.
        try:
            status.move(application, Application.Status.DOCS_PENDING)
        except status.InvalidStatusMove as exc:
            return conflict(exc)

    try:
        result = documents.read_upload(application, serializer.validated_data["file"], doc_type)
    except documents.UploadRejected as exc:
        return Response({"detail": exc.message, "code": exc.code}, status=http.HTTP_400_BAD_REQUEST)
    audit.record(request, audit.Action.DOCUMENT_UPLOAD, application=application)

    if doc_type == Document.DocType.INVOICE:
        # A new invoice: the customer confirms its details again before they are used.
        Vehicle.objects.filter(application=application).update(confirmed_by_customer=False)
    try:
        journey.settle(application)
    except status.InvalidStatusMove as exc:
        return conflict(exc)
    return Response(
        {
            "document": document_data(result.document),
            "problems": [p.as_dict() for p in result.problems],
            "manual_entry": result.manual_entry,
            "application": application_data(application),
        },
        status=http.HTTP_201_CREATED,
    )


@api_view(["GET"])
@permission_classes([IsCustomer])
def document_file(request, application_id, document_id):
    """The customer's own uploaded file. There is no public URL for uploads."""
    application = own_application(request, application_id)
    document = get_object_or_404(Document.objects.filter(application=application), pk=document_id)
    upload_dir = settings.UPLOAD_DIR.resolve()
    path = (upload_dir / document.file_path).resolve()
    if path.parent != upload_dir or not path.is_file():
        raise Http404
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    response = FileResponse(open(path, "rb"), content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    return response


@api_view(["PUT"])
@permission_classes([IsCustomer])
def confirm_vehicle(request, application_id):
    """Body: the invoice fields as confirmed (see VehicleSerializer).
    Runs the vehicle rules. A chassis number the customer must fix is a 400 with problems,
    and nothing is saved. Anything an ops reviewer decides is saved in flags and doesn't
    block the quote. 200 with problems (the ops-review ones) and the application."""
    application = own_application(request, application_id)
    if application.status not in journey.DOCUMENT_STAGE + journey.REUPLOAD_STAGE:
        return wrong_status(application, "change the vehicle details")
    invoice = journey.latest_document(application, Document.DocType.INVOICE)
    if invoice is None or invoice.status == Document.Status.NEEDS_REUPLOAD:
        return Response({"detail": "Upload the invoice first."}, status=http.HTTP_409_CONFLICT)
    serializer = VehicleSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    chassis = data["chassis_no"]
    typed = data.get("typed_chassis_no")
    fixes = [p for p in (
        rules.check_chassis_format(typed if typed is not None else chassis),
        rules.check_chassis_mismatch(typed, chassis) if typed is not None else None,
    ) if p]
    if fixes:
        return Response(
            {"detail": fixes[0].message, "problems": [p.as_dict() for p in fixes]},
            status=http.HTTP_400_BAD_REQUEST,
        )

    fields = {k: v for k, v in data.items() if k != "typed_chassis_no"}
    fields["chassis_no"] = rules.normalise_chassis(chassis)
    for name in ("buyer_name", "make", "model", "variant", "engine_no", "dealer_name"):
        fields[name] = fields[name].strip()
    try:
        with transaction.atomic():
            if application.status in journey.REUPLOAD_STAGE:
                # Checked but no plan chosen yet: changed details re-open the checks.
                status.move(application, Application.Status.DOCS_PENDING)
            Vehicle.objects.update_or_create(
                application=application, defaults={**fields, "confirmed_by_customer": True},
            )
            problems = journey.settle(application)
    except status.InvalidStatusMove as exc:
        return conflict(exc)
    return Response({"problems": [p.as_dict() for p in problems], "application": application_data(application)})


# --- Screen 4: preferences ------------------------------------------------------------------


@api_view(["PUT"])
@permission_classes([IsCustomer])
def save_preferences(request, application_id):
    """Body: the preference keys (design section 7). Replaces what was stored. 200 with
    the keys and the coverage band, once the vehicle is known, for the slider."""
    application = own_application(request, application_id)
    if application.status in journey.SUBMITTED:
        return wrong_status(application, "change your answers")
    serializer = PreferencesSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    keys = serializer.keys()

    band = None
    vehicle = journey.confirmed_vehicle(application)
    if vehicle is not None:
        band = pricing.idv_band(pricing.standard_idv(vehicle.ex_showroom_price))
        amount = keys.get("coverage_amount")
        if amount is not None and not band["min"] <= amount <= band["max"]:
            return pricing_error(pricing.CoverageOutOfBand(amount, band))

    Preferences.objects.update_or_create(
        application=application, defaults={"keys": keys, "source": Preferences.Source.FORM},
    )
    return Response({"keys": keys, "coverage_band": band})


# --- Screen 5: plans, quotes and submit -----------------------------------------------------


@api_view(["POST"])
@permission_classes([IsCustomer])
def recommendations(request, application_id):
    """No body. Ranks the plans for the stored preferences (insurance_core.recommend) and
    saves a quote for every plan shown. 200 with the ranking; each plan carries quote_id,
    which the customer can submit straight away."""
    application = own_application(request, application_id)
    EmptySerializer(data=request.data).is_valid(raise_exception=True)
    if application.status not in journey.PRICING_STAGE:
        return wrong_status(application, "see plans")
    keys = stored_keys(application)
    if not keys.get("cover_level"):
        return Response(
            {"detail": "Answer what you want covered (cover_level) before we can rank plans."},
            status=http.HTTP_400_BAD_REQUEST,
        )
    car, zone = car_and_zone(application)
    plans_by_code = {plan["code"]: plan for plan in catalogue()}
    try:
        result = recommend.recommend(keys, car, zone, plans=list(plans_by_code.values()))
    except pricing.PricingError as exc:
        return pricing_error(exc)

    shown = result["plans"] + ([result["just_over_budget"]] if result["just_over_budget"] else [])
    with transaction.atomic():
        for plan in shown:
            config = pricing.plan_config(plans_by_code[plan["code"]], keys.get("coverage_amount"))
            plan["quote_id"] = save_quote(application, plan["code"], config, plan["price"]).pk
    return Response(result)


@api_view(["POST"])
@permission_classes([IsCustomer])
def create_quote(request, application_id):
    """Prices a catalogue plan or a custom configuration and saves the quote (see
    QuoteSerializer for the body). The coverage amount defaults to the one in the
    preferences, then to the standard IDV. Outside the 90-110% band: 400 with min and max.
    Moves a VERIFIED or FLAGGED application to QUOTED. 201 with the quote."""
    application = own_application(request, application_id)
    if application.status not in journey.PRICING_STAGE:
        return wrong_status(application, "get a quote")
    serializer = QuoteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    coverage = data.get("coverage_amount") or stored_keys(application).get("coverage_amount")
    if data["plan_code"] == CUSTOM:
        config = {
            "cover_level": data["cover_level"],
            "coverage_amount": coverage,
            "addons": data.get("addons", []),
            "deductible": data.get("deductible", 0),
        }
    else:
        config = pricing.plan_config(Plan.objects.values().get(code=data["plan_code"]), coverage)
    car, zone = car_and_zone(application)
    try:
        priced = pricing.price(config, car, zone)
    except pricing.PricingError as exc:
        return pricing_error(exc)

    try:
        with transaction.atomic():
            quote = save_quote(application, data["plan_code"], config, priced)
            if application.status != S.QUOTED:
                status.move(application, S.QUOTED)  # plan chosen
    except status.InvalidStatusMove as exc:
        return conflict(exc)
    return Response({**quote_data(quote), "status": application.status}, status=http.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsCustomer])
def submit(request, application_id):
    """Body {"quote_id"}: one of this application's quotes. With no flags the policy is
    issued (simulated: ISSUED and a policy number); with flags the application goes to an
    ops reviewer (IN_REVIEW). 200 with the application."""
    application = own_application(request, application_id)
    serializer = SubmitSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if application.status not in journey.PRICING_STAGE:
        return wrong_status(application, "submit")
    quote = application.quotes.filter(pk=serializer.validated_data["quote_id"]).first()
    if quote is None:
        return Response({"quote_id": ["Not one of this application's quotes."]}, status=http.HTTP_400_BAD_REQUEST)
    try:
        journey.submit(application, quote)
    except status.InvalidStatusMove as exc:
        return conflict(exc)
    audit.record(request, audit.Action.SUBMISSION, application=application)
    return Response(application_data(application))
