"""Login and audit tables (docs/design.md section 3, docs/auth.md)."""

import hashlib
import hmac

from django.conf import settings
from django.db import models
from django.db.models import F
from django.utils import timezone


class PhoneOTP(models.Model):
    """A one-time login code for a customer's phone. Only the hash is stored."""

    phone = models.CharField(max_length=15, db_index=True)
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "phone_otps"
        ordering = ["-created_at"]
        verbose_name = "phone OTP"

    def __str__(self):
        return f"OTP for {self.phone} at {self.created_at:%Y-%m-%d %H:%M}"

    @staticmethod
    def hash_code(phone, code):
        """Keyed hash of the code. A plain hash of 6 digits could be reversed by trying all million."""
        message = f"{phone}:{code}".encode()
        return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()

    @property
    def cancelled(self):
        return self.attempts >= settings.OTP_MAX_ATTEMPTS

    def is_usable(self):
        return not self.used and not self.cancelled and timezone.now() < self.expires_at

    def verify(self, code):
        """True if the code is right and the OTP can still be used. A wrong code counts as an attempt."""
        if not self.is_usable():
            return False
        if hmac.compare_digest(self.code_hash, self.hash_code(self.phone, str(code))):
            return True
        # Counted in the database, so two requests at once can't both get a free attempt.
        PhoneOTP.objects.filter(pk=self.pk).update(attempts=F("attempts") + 1)
        self.refresh_from_db(fields=["attempts"])
        return False

    def mark_used(self):
        """Use the code up. False if another request used it first."""
        claimed = PhoneOTP.objects.filter(pk=self.pk, used=False).update(used=True)
        self.used = True
        return claimed == 1


class Customer(models.Model):
    """A customer's profile. One per user in the `customer` group."""

    class Zone(models.TextChoices):
        A = "A", "Zone A"
        B = "B", "Zone B"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="customer")
    name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=15, unique=True)
    email = models.EmailField(blank=True)
    city = models.CharField(max_length=80, blank=True)
    zone = models.CharField(max_length=1, choices=Zone.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "customers"

    def __str__(self):
        return self.name or self.phone


class AuditEvent(models.Model):
    """Who did what, and when. Never holds OTP codes, passwords, session IDs or ID numbers."""

    class Action(models.TextChoices):
        LOGIN_SUCCESS = "login_success"
        LOGIN_FAILURE = "login_failure"
        OTP_REQUEST = "otp_request"
        LOGOUT = "logout"
        DOCUMENT_UPLOAD = "document_upload"
        SUBMISSION = "submission"
        OPS_DECISION = "ops_decision"
        ROLE_CHANGE = "role_change"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events"
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    application = models.ForeignKey(
        "applications.Application", null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events"
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_events"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} by {self.user_id or 'anonymous'}"
