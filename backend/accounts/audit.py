"""Write audit events (docs/auth.md, "Audit log").

Never pass OTP codes, passwords, session IDs or ID numbers: the table has no
place for them, and that is on purpose.
"""

from .models import AuditEvent

Action = AuditEvent.Action


def record(request, action, user=None, application=None):
    if user is None and request.user.is_authenticated:
        user = request.user
    return AuditEvent.objects.create(
        user=user,
        action=action,
        application=application,
        # REMOTE_ADDR, not X-Forwarded-For: a client can set that header to anything.
        ip_address=request.META.get("REMOTE_ADDR") or None,
    )
