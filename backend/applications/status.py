"""Application status changes (the diagram in docs/design.md section 5).

move() is the only place that changes Application.status. It refuses any move the
diagram doesn't have, and it won't overwrite a change another request made meanwhile.
"""

from django.db import transaction
from django.utils import timezone

from applications.models import Application

S = Application.Status

ALLOWED_MOVES = {
    S.DRAFT: {S.DOCS_PENDING},  # details saved
    S.DOCS_PENDING: {S.NEEDS_CUSTOMER_ACTION, S.VERIFIED, S.FLAGGED},  # checks run
    S.NEEDS_CUSTOMER_ACTION: {S.DOCS_PENDING},  # re-upload
    # Plan chosen, or the customer uploads a document again before choosing one: back to
    # DOCS_PENDING so every check runs again on the new document.
    S.VERIFIED: {S.QUOTED, S.DOCS_PENDING},
    S.FLAGGED: {S.QUOTED, S.DOCS_PENDING},
    S.QUOTED: {S.ISSUED, S.IN_REVIEW},  # submitted, without or with flags
    S.IN_REVIEW: {S.ISSUED, S.NEEDS_CUSTOMER_ACTION, S.REJECTED},  # ops decision
    S.ISSUED: set(),
    S.REJECTED: set(),
}


class InvalidStatusMove(Exception):
    def __init__(self, current, new, reason=None):
        self.current = current
        self.new = new
        super().__init__(reason or f"Can't move an application from {current} to {new}")


def can_move(current, new):
    return new in ALLOWED_MOVES.get(current, set())


def move(application, new):
    """Change application.status to new, or raise InvalidStatusMove.

    The update only applies if the row still has the status this object was loaded with,
    so two requests racing (say, a double-clicked submit) can't both move it.
    """
    current = application.status
    if not can_move(current, new):
        raise InvalidStatusMove(current, new)
    now = timezone.now()  # update() skips auto_now, so set updated_at here
    with transaction.atomic():
        updated = Application.objects.filter(pk=application.pk, status=current).update(status=new, updated_at=now)
        if updated != 1:
            raise InvalidStatusMove(current, new, "The application changed meanwhile. Load it again and retry.")
    application.status = new
    application.updated_at = now
    return application
