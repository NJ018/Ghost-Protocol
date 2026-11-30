"""Application tables and reference data (docs/design.md section 3).

Money is stored in whole rupees.
"""

import uuid

from django.db import models


class Application(models.Model):
    """One customer's request to insure one car. UUID keys so IDs can't be guessed."""

    class Status(models.TextChoices):
        # docs/design.md section 5
        DRAFT = "DRAFT"
        DOCS_PENDING = "DOCS_PENDING"
        NEEDS_CUSTOMER_ACTION = "NEEDS_CUSTOMER_ACTION"
        VERIFIED = "VERIFIED"
        FLAGGED = "FLAGGED"
        QUOTED = "QUOTED"
        IN_REVIEW = "IN_REVIEW"
        ISSUED = "ISSUED"
        REJECTED = "REJECTED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey("accounts.Customer", on_delete=models.CASCADE, related_name="applications")
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.DRAFT)
    flags = models.JSONField(default=list, blank=True, help_text="Reason codes, e.g. NAME_MISMATCH")
    chosen_quote = models.ForeignKey(
        "Quote", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="The quote the customer submitted",
    )
    policy_number = models.CharField(
        max_length=20, null=True, blank=True, unique=True, help_text="Set when the policy is issued (simulated)",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "applications"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.id} ({self.status})"


class Document(models.Model):
    """An uploaded invoice or ID. The file sits under a random name in UPLOAD_DIR."""

    class DocType(models.TextChoices):
        INVOICE = "invoice"
        ID_PROOF = "id_proof"

    class Status(models.TextChoices):
        UPLOADED = "uploaded"  # saved, not read yet
        EXTRACTED = "extracted"  # the AI service returned fields (an invoice may still have some missing)
        NEEDS_REUPLOAD = "needs_reupload"  # wrong document, or an ID we can't read
        MANUAL_ENTRY = "manual_entry"  # AI service failed; customer types the fields

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=16, choices=DocType.choices)
    file_path = models.CharField(max_length=255)
    extracted = models.JSONField(default=dict, blank=True, help_text="ID number kept as last 4 digits only")
    confidence = models.JSONField(default=dict, blank=True)
    problems = models.JSONField(default=list, blank=True, help_text="Customer-fixable problems from the upload checks")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.UPLOADED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "documents"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.doc_type} for {self.application_id}"


class Vehicle(models.Model):
    """The car's details after the customer has confirmed them."""

    application = models.OneToOneField(Application, on_delete=models.CASCADE, related_name="vehicle")
    buyer_name = models.CharField(max_length=120, blank=True, help_text="Buyer's name on the invoice")
    make = models.CharField(max_length=60)
    model = models.CharField(max_length=60)
    variant = models.CharField(max_length=60)
    fuel = models.CharField(max_length=16)
    engine_cc = models.PositiveIntegerField()
    ex_showroom_price = models.PositiveIntegerField()
    chassis_no = models.CharField(max_length=17)
    engine_no = models.CharField(max_length=40, blank=True)
    invoice_date = models.DateField(null=True, blank=True)
    dealer_name = models.CharField(max_length=120, blank=True)
    confirmed_by_customer = models.BooleanField(default=False)

    class Meta:
        db_table = "vehicles"

    def __str__(self):
        return f"{self.make} {self.model} {self.variant}"


class Preferences(models.Model):
    """The answers on screen 4 (docs/design.md section 7, "Preference keys")."""

    class Source(models.TextChoices):
        FORM = "form"
        ASSISTANT = "assistant"

    application = models.OneToOneField(Application, on_delete=models.CASCADE, related_name="preferences")
    keys = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.FORM)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "preferences"
        verbose_name_plural = "preferences"

    def __str__(self):
        return f"Preferences for {self.application_id}"


class Plan(models.Model):
    """A catalogue plan. Seeded from insurance_core/data/plans.json."""

    code = models.CharField(max_length=8, primary_key=True)
    name = models.CharField(max_length=60)
    own_damage = models.BooleanField()
    addons = models.JSONField(default=list, blank=True)
    deductible = models.PositiveIntegerField(null=True, blank=True, help_text="Rupees. Empty for third-party only")
    tags = models.JSONField(default=list, blank=True)
    summary = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=0, help_text="Order in plans.json")

    class Meta:
        db_table = "plans"
        ordering = ["position", "code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class Quote(models.Model):
    """Every price shown to the customer. An empty plan means a custom configuration."""

    CUSTOM = "CUSTOM"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="quotes")
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT, related_name="quotes")
    config = models.JSONField(default=dict, blank=True)
    idv = models.PositiveIntegerField()
    breakdown = models.JSONField(default=dict, blank=True)
    total = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "quotes"
        ordering = ["-created_at"]

    @property
    def plan_code(self):
        return self.plan_id or self.CUSTOM

    def __str__(self):
        return f"{self.plan_code} Rs {self.total}"


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        CUSTOMER = "customer"
        ASSISTANT = "assistant"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="chat_messages")
    role = models.CharField(max_length=16, choices=Role.choices)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "chat_messages"
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.role}: {self.text[:40]}"


class AILog(models.Model):
    """One AI service call, from its `meta` block. No images and no personal details."""

    class Pipeline(models.TextChoices):
        EXTRACT_INVOICE = "extract_invoice"
        EXTRACT_ID = "extract_id"
        ASSISTANT = "assistant"

    application = models.ForeignKey(
        Application, null=True, blank=True, on_delete=models.SET_NULL, related_name="ai_logs"
    )
    pipeline = models.CharField(max_length=32, choices=Pipeline.choices)
    model = models.CharField(max_length=80, blank=True)
    prompt_version = models.CharField(max_length=40, blank=True)
    output = models.JSONField(default=dict, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    ok = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_logs"
        ordering = ["-created_at"]
        verbose_name = "AI log"

    def __str__(self):
        return f"{self.pipeline} {'ok' if self.ok else 'failed'}"


class PriceListEntry(models.Model):
    """A car on our price list. Seeded from backend/data/seed/price_list.csv.

    The rules in step 6 compare invoices against it (UNKNOWN_MODEL, PRICE_MISMATCH, CC_MISMATCH).
    """

    make = models.CharField(max_length=60)
    model = models.CharField(max_length=60)
    variant = models.CharField(max_length=60)
    fuel = models.CharField(max_length=16)
    engine_cc = models.PositiveIntegerField()
    ex_showroom_price = models.PositiveIntegerField()

    class Meta:
        db_table = "price_list"
        ordering = ["make", "model", "variant"]
        verbose_name = "price list entry"
        verbose_name_plural = "price list"
        constraints = [
            models.UniqueConstraint(fields=["make", "model", "variant", "fuel"], name="unique_price_list_car"),
        ]

    def __str__(self):
        return f"{self.make} {self.model} {self.variant} {self.fuel}"
