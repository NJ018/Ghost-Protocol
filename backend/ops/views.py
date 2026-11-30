"""Ops review API (docs/design.md section 4, docs/auth.md "What each role can do").

Every view needs IsOpsReviewer. Reviewers only ever see applications in IN_REVIEW: anything
else is 404, the same as an ID that doesn't exist. Superusers (admin) can open any status,
as auth.md allows, but can only decide applications in review like everyone else.
"""

import mimetypes

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts import audit
from accounts.audit import Action
from accounts.permissions import IsOpsReviewer
from applications import status as app_status
from applications.models import Application, Document
from applications.policy import issue_policy
from config.serializers import StrictSerializer
from ops import review
from ops.models import ReviewTask

S = Application.Status
Decision = ReviewTask.Decision


def visible_applications(user):
    queryset = Application.objects.select_related("customer", "submitted_quote__plan")
    return queryset if user.is_superuser else queryset.filter(status=S.IN_REVIEW)


@api_view(["GET"])
@permission_classes([IsOpsReviewer])
def queue(request):
    """Applications waiting for a decision, the longest-waiting first."""
    items = [review.queue_item(a) for a in Application.objects.filter(status=S.IN_REVIEW).select_related("customer")]
    items.sort(key=lambda item: item["in_review_since"])
    return Response(items)


@api_view(["GET"])
@permission_classes([IsOpsReviewer])
def application_detail(request, application_id):
    application = get_object_or_404(visible_applications(request.user), pk=application_id)
    return Response(review.application_detail(application))


@api_view(["GET"])
@permission_classes([IsOpsReviewer])
def document_file(request, application_id, doc_id):
    """Streams an uploaded file. There is no public URL for uploads (auth.md, "Uploaded files")."""
    application = get_object_or_404(visible_applications(request.user), pk=application_id)
    document = get_object_or_404(Document, pk=doc_id, application=application)
    upload_dir = settings.UPLOAD_DIR.resolve()
    path = (upload_dir / document.file_path).resolve()
    # file_path is always a random name we chose, but never follow one outside UPLOAD_DIR.
    if path.parent != upload_dir or not path.is_file():
        raise Http404
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    response = FileResponse(open(path, "rb"), content_type=content_type)
    response["Content-Disposition"] = "inline"
    response["Cache-Control"] = "private, no-store"
    return response


class DecisionSerializer(StrictSerializer):
    decision = serializers.ChoiceField(choices=Decision.choices)
    note = serializers.CharField(max_length=1000, allow_blank=True, required=False, default="", trim_whitespace=True)

    def validate(self, data):
        if data["decision"] != Decision.APPROVE and not data["note"]:
            raise serializers.ValidationError({"note": ["Tell the customer why: a note is needed to reject or ask for more."]})
        return data


NEXT_STATUS = {Decision.REJECT: S.REJECTED, Decision.ASK_CUSTOMER: S.NEEDS_CUSTOMER_ACTION}


@api_view(["POST"])
@permission_classes([IsOpsReviewer])
def decision(request, application_id):
    """Body {"decision": "approve" | "reject" | "ask_customer", "note"}. The note is shown to
    the customer, and is required unless approving. Returns {status, policy_number, decision}."""
    application = get_object_or_404(visible_applications(request.user), pk=application_id)
    serializer = DecisionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    choice, note = serializer.validated_data["decision"], serializer.validated_data["note"]

    try:
        with transaction.atomic():
            if choice == Decision.APPROVE:
                issue_policy(application)
            else:
                app_status.move(application, NEXT_STATUS[choice])
            task = review.open_review_task(application) or ReviewTask(application=application, reasons=application.flags)
            task.decision = choice
            task.reviewer = request.user
            task.reviewer_note = note
            task.decided_at = timezone.now()
            task.save()
    except app_status.InvalidStatusMove as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

    audit.record(request, Action.OPS_DECISION, application=application)
    return Response({"status": application.status, "policy_number": application.policy_number, "decision": choice})
