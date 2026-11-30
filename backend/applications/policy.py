"""Issuing a policy (simulated: a status change and a policy number, design section 13).

Both ways to ISSUED use issue_policy(): the customer's submit with no flags (step 8) and an
ops reviewer's approval (step 11).
"""

import secrets

from django.db import IntegrityError, transaction
from django.utils import timezone

from applications import status
from applications.models import Application

ATTEMPTS = 5


def new_policy_number():
    """FC-2026-482913: the year and 6 random digits. Random, so numbers can't be guessed."""
    return f"FC-{timezone.localdate().year}-{secrets.randbelow(10**6):06d}"


def issue_policy(application):
    """Move the application to ISSUED and give it a policy number, in one transaction.

    Raises status.InvalidStatusMove if the application can't be issued from its status.
    """
    for _ in range(ATTEMPTS):
        number = new_policy_number()
        try:
            with transaction.atomic():
                status.move(application, Application.Status.ISSUED)
                Application.objects.filter(pk=application.pk).update(policy_number=number)
        except IntegrityError:
            # Another policy already has this number: roll back the move and draw again.
            application.refresh_from_db(fields=["status", "updated_at"])
            continue
        application.policy_number = number
        return number
    raise RuntimeError("Couldn't find an unused policy number")
