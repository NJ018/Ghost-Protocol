from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    """Sets the csrftoken cookie. The app calls this once when it loads (docs/auth.md)."""
    return Response({"detail": "CSRF cookie set"})


# Built in step 3 (docs/auth.md, "Authentication"):
# otp/request, otp/verify, login, logout, me
