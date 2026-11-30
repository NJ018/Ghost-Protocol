"""Ops review tables (docs/design.md section 3, docs/auth.md)."""

from django.conf import settings
from django.db import models


class ReviewTask(models.Model):
    """A flagged application waiting for, or decided by, an ops reviewer."""

    class Decision(models.TextChoices):
        APPROVE = "approve"
        REJECT = "reject"
        ASK_CUSTOMER = "ask_customer"

    application = models.ForeignKey(
        "applications.Application", on_delete=models.CASCADE, related_name="review_tasks"
    )
    reasons = models.JSONField(default=list, blank=True, help_text="Reason codes that sent it to review")
    decision = models.CharField(max_length=16, choices=Decision.choices, blank=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="review_tasks"
    )
    reviewer_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "review_tasks"
        ordering = ["created_at"]

    def __str__(self):
        return f"Review of {self.application_id}: {self.decision or 'pending'}"
