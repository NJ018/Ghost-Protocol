from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

import ai_client


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    """Django is up. Also reports whether the AI service answers.

    If the AI service is down, Django still works: customers can type their
    details and get plans ranked from the form (docs/ai-service.md).
    """
    try:
        ai = ai_client.health()
        ai_service = {"ok": bool(ai.get("ok")), "mode": ai.get("mode")}
    except ai_client.AIServiceError:
        ai_service = {"ok": False, "mode": None}
    return Response({"status": "ok", "ai_service": ai_service})
