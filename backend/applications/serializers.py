"""Request serializers for the customer API, and the shapes it answers with.

Every request serializer is a StrictSerializer, so unknown fields are a 400
(docs/design.md section 11).
"""

from insurance_core import pricing, recommend
from rest_framework import serializers

from config.serializers import StrictSerializer

from .models import Document, Plan, Quote

CUSTOM = Quote.CUSTOM
DEDUCTIBLES = sorted(int(d) for d in pricing.load_rates()["deductible_discount"])
ADDONS = sorted(pricing.load_rates()["addons"])


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ["code", "name", "own_damage", "addons", "deductible", "tags", "summary"]


# --- Requests -------------------------------------------------------------------------------


class DetailsSerializer(StrictSerializer):
    """Screen 1. The phone number comes from the login."""

    name = serializers.CharField(max_length=120)
    email = serializers.EmailField(max_length=254)
    city = serializers.CharField(max_length=80)


class UploadSerializer(StrictSerializer):
    file = serializers.FileField(allow_empty_file=True)  # documents.check_upload explains an empty file


class VehicleSerializer(StrictSerializer):
    """Screen 2: the invoice fields as the customer confirmed or corrected them, and the
    chassis number they typed from the car itself."""

    buyer_name = serializers.CharField(max_length=120)
    make = serializers.CharField(max_length=60)
    model = serializers.CharField(max_length=60)
    variant = serializers.CharField(max_length=60)
    fuel = serializers.CharField(max_length=16)
    engine_cc = serializers.IntegerField(min_value=1, max_value=10_000)
    ex_showroom_price = serializers.IntegerField(min_value=1, max_value=1_000_000_000)
    chassis_no = serializers.CharField(max_length=40, help_text="As printed on the invoice")
    typed_chassis_no = serializers.CharField(max_length=40, help_text="As typed by the customer")
    engine_no = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    invoice_date = serializers.DateField()
    dealer_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")

    def validate_fuel(self, value):
        return value.strip().lower()


class PreferencesSerializer(StrictSerializer):
    """Screen 4: the preference keys in design section 7. All optional here; recommendations
    need cover_level. A PUT replaces every stored key."""

    coverage_amount = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    budget_max = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    cover_level = serializers.ChoiceField(pricing.COVER_LEVELS, required=False, allow_null=True)
    usage = serializers.ChoiceField(recommend.USAGES, required=False, allow_null=True)
    parking = serializers.ChoiceField(recommend.PARKINGS, required=False, allow_null=True)
    flood_area = serializers.ChoiceField(recommend.FLOOD_ANSWERS, required=False, allow_null=True)
    priorities = serializers.ListField(
        child=serializers.ChoiceField(recommend.PRIORITIES), required=False, max_length=recommend.MAX_PRIORITIES,
    )
    deductible = serializers.ChoiceField(DEDUCTIBLES, required=False, allow_null=True)
    ask = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate_priorities(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Pick each priority once.")
        return value

    def keys(self):
        """The answers given, without empty ones."""
        return {k: v for k, v in self.validated_data.items() if v not in (None, "", [])}


class EmptySerializer(StrictSerializer):
    """For POSTs that take no body: anything sent is an unknown field."""


class QuoteSerializer(StrictSerializer):
    """A catalogue plan ({"plan_code": "MG"}, optionally with coverage_amount), or a custom
    configuration ({"plan_code": "CUSTOM", "cover_level", "addons", "deductible", ...})."""

    plan_code = serializers.CharField(max_length=8)
    coverage_amount = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    cover_level = serializers.ChoiceField(pricing.COVER_LEVELS, required=False)
    addons = serializers.ListField(child=serializers.ChoiceField(ADDONS), required=False, max_length=len(ADDONS))
    deductible = serializers.ChoiceField(DEDUCTIBLES, required=False)

    def validate(self, data):
        custom_only = [name for name in ("cover_level", "addons", "deductible") if name in data]
        if data["plan_code"] == CUSTOM:
            if "cover_level" not in data:
                raise serializers.ValidationError({"cover_level": ["Required for a custom plan."]})
        elif custom_only:
            raise serializers.ValidationError(
                {name: ["Only for plan_code CUSTOM: a catalogue plan has fixed cover."] for name in custom_only}
            )
        elif not Plan.objects.filter(code=data["plan_code"]).exists():
            raise serializers.ValidationError({"plan_code": ["Unknown plan."]})
        return data


class SubmitSerializer(StrictSerializer):
    quote_id = serializers.IntegerField(min_value=1)


# --- Responses ------------------------------------------------------------------------------


def document_data(document):
    """No file path: the file is only served by the document file endpoint."""
    return {
        "id": document.pk,
        "doc_type": document.doc_type,
        "status": document.status,
        "extracted": document.extracted,
        "fields": document.extracted,  # the name the frontend reads
        "confidence": document.confidence,
        "problems": document.problems,
        "created_at": document.created_at,
    }


def quote_data(quote):
    return {
        "id": quote.pk,
        "plan_code": quote.plan_code,
        "config": quote.config,
        "idv": quote.idv,
        "total": quote.total,
        "breakdown": quote.breakdown,
        "created_at": quote.created_at,
    }


def _latest_document(application, doc_type):
    document = application.documents.filter(doc_type=doc_type).order_by("-created_at", "-pk").first()
    return document_data(document) if document else None


def application_data(application):
    """GET /api/applications/{id}: everything the five screens need to pick up where the
    customer left off."""
    customer = application.customer
    vehicle = getattr(application, "vehicle", None)
    preferences = getattr(application, "preferences", None)
    review = application.review_tasks.exclude(decision="").order_by("-decided_at").first()
    return {
        "id": application.pk,
        "status": application.status,
        "flags": application.flags,
        "details": {
            "name": customer.name, "phone": customer.phone, "email": customer.email,
            "city": customer.city, "zone": customer.zone,
        },
        "documents": [document_data(d) for d in application.documents.order_by("-created_at", "-pk")],
        # The latest upload of each kind: what screens 2 and 3 show.
        # Standard IDV (ex-showroom less 5%) once the car is known: the coverage sliders use it.
        "idv": pricing.standard_idv(vehicle.ex_showroom_price) if vehicle else None,
        "invoice": _latest_document(application, Document.DocType.INVOICE),
        "id_proof": _latest_document(application, Document.DocType.ID_PROOF),
        "vehicle": None if vehicle is None else {
            "buyer_name": vehicle.buyer_name, "make": vehicle.make, "model": vehicle.model,
            "variant": vehicle.variant, "fuel": vehicle.fuel, "engine_cc": vehicle.engine_cc,
            "ex_showroom_price": vehicle.ex_showroom_price, "chassis_no": vehicle.chassis_no,
            "engine_no": vehicle.engine_no, "invoice_date": vehicle.invoice_date,
            "dealer_name": vehicle.dealer_name, "confirmed_by_customer": vehicle.confirmed_by_customer,
        },
        "preferences": None if preferences is None else {
            "keys": preferences.keys, "source": preferences.source, "updated_at": preferences.updated_at,
        },
        "chosen_quote": quote_data(application.chosen_quote) if application.chosen_quote else None,
        "policy_number": application.policy_number,
        # The last ops decision, so the customer sees why they were asked for more or rejected.
        "review": None if review is None else {
            "decision": review.decision, "note": review.reviewer_note, "decided_at": review.decided_at,
        },
        "created_at": application.created_at,
        "updated_at": application.updated_at,
    }

