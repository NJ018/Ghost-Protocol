"""Issuing one-time login codes (docs/auth.md, "Customers: phone and OTP")."""

import logging
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import PhoneOTP

log = logging.getLogger(__name__)

# Indian mobile numbers: 10 digits starting 6-9, optionally written with +91 or a leading 0.
PHONE_RE = re.compile(r"^(?:\+?91|0)?([6-9]\d{9})$")


class RateLimited(Exception):
    pass


def normalize_phone(raw):
    """'+91 98765-43210' -> '9876543210'. None if it isn't a valid mobile number."""
    match = PHONE_RE.match(re.sub(r"[\s\-()]", "", raw or ""))
    return match.group(1) if match else None


def generate_code():
    return f"{secrets.randbelow(1_000_000):06d}"


def issue(phone):
    """Create a new OTP for the phone and "send" it. Raises RateLimited after too many requests."""
    now = timezone.now()
    window_start = now - timedelta(seconds=settings.OTP_REQUEST_WINDOW_SECONDS)
    if PhoneOTP.objects.filter(phone=phone, created_at__gte=window_start).count() >= settings.OTP_REQUEST_LIMIT:
        raise RateLimited

    # Only the newest code works: retire any earlier ones still open.
    PhoneOTP.objects.filter(phone=phone, used=False).update(used=True)

    code = generate_code()
    otp = PhoneOTP.objects.create(
        phone=phone,
        code_hash=PhoneOTP.hash_code(phone, code),
        expires_at=now + timedelta(seconds=settings.OTP_TTL_SECONDS),
    )
    send(phone, code)
    return otp


def send(phone, code):
    if settings.OTP_DEMO_MODE:
        # Simulated SMS (docs/auth.md, "What's simulated").
        log.info("Demo OTP for %s: %s (valid %d minutes)", phone, code, settings.OTP_TTL_SECONDS // 60)
    else:
        log.warning("No SMS provider is set up, so the OTP for %s was not sent. Set OTP_DEMO_MODE=1.", phone)
