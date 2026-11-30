"""Login, logout and who-am-I (docs/auth.md, "Authentication")."""

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import audit, otp
from .audit import Action
from .backends import OTPBackend, customer_user
from .permissions import CsrfProtected
from .serializers import LoginSerializer, OTPRequestSerializer, OTPVerifySerializer


def role_of(user):
    if user.is_superuser:
        return "admin"
    groups = set(user.groups.values_list("name", flat=True))
    if "ops_reviewer" in groups:
        return "ops_reviewer"
    if "customer" in groups:
        return "customer"
    return None


def me_payload(user):
    role = role_of(user)
    data = {"id": user.pk, "role": role}
    customer = getattr(user, "customer", None)  # None for staff, or a customer made by hand in admin
    if role == "customer" and customer is not None:
        data["phone"] = customer.phone
    else:
        data["username"] = user.get_username()
    return data


@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    """Sets the csrftoken cookie. The app calls this once when it loads (docs/auth.md)."""
    return Response({"detail": "CSRF cookie set"})


@api_view(["POST"])
@permission_classes([CsrfProtected])
def otp_request(request):
    """Body {"phone"}. Creates a 6-digit code, valid for 5 minutes, printed in the log in demo mode."""
    serializer = OTPRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        otp.issue(serializer.validated_data["phone"])
    except otp.RateLimited:
        return Response(
            {"detail": "Too many codes requested for this number. Try again in 15 minutes."},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    audit.record(request, Action.OTP_REQUEST)
    return Response({"detail": "Code sent", "expires_in": settings.OTP_TTL_SECONDS})


@api_view(["POST"])
@permission_classes([CsrfProtected])
def otp_verify(request):
    """Body {"phone", "code"}. Logs the customer in, creating their account on first login."""
    serializer = OTPVerifySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    # OTPBackend is called directly, not through authenticate(), so wrong codes
    # don't count towards the django-axes password lockout (see settings.py).
    user = OTPBackend().authenticate(request, **serializer.validated_data)
    if user is None:
        audit.record(request, Action.LOGIN_FAILURE)
        return Response(
            {"detail": "That code is wrong or has expired. Check it, or ask for a new one."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    login(request, user, backend="accounts.backends.OTPBackend")
    request.session.set_expiry(settings.CUSTOMER_SESSION_SECONDS)
    audit.record(request, Action.LOGIN_SUCCESS, user=user)
    return Response(me_payload(user))


@api_view(["POST"])
@permission_classes([CsrfProtected])
def phone_login(request):
    """Body {"phone"}. Logs the customer in with their phone number alone, creating their
    account on first login. Replaces the OTP step for the demo: it proves nothing about who
    the customer is, only gives them a session that owns their applications."""
    serializer = OTPRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = customer_user(serializer.validated_data["phone"])
    if not user.is_active:
        audit.record(request, Action.LOGIN_FAILURE)
        return Response({"detail": "This account is disabled."}, status=status.HTTP_403_FORBIDDEN)
    login(request, user, backend="accounts.backends.OTPBackend")
    request.session.set_expiry(settings.CUSTOMER_SESSION_SECONDS)
    audit.record(request, Action.LOGIN_SUCCESS, user=user)
    return Response(me_payload(user))


@api_view(["POST"])
@permission_classes([CsrfProtected])
def ops_login(request):
    """Body {"username", "password"}. For ops reviewers and admins. Locked after 5 failures (django-axes)."""
    serializer = LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    # axes flags a lockout on the Django request, so pass that rather than DRF's wrapper.
    user = authenticate(request._request, **serializer.validated_data)
    if user is None or role_of(user) not in ("ops_reviewer", "admin"):
        audit.record(request, Action.LOGIN_FAILURE)
        return Response({"detail": "Wrong username or password."}, status=status.HTTP_400_BAD_REQUEST)
    login(request, user)
    request.session.set_expiry(settings.OPS_SESSION_SECONDS)
    audit.record(request, Action.LOGIN_SUCCESS, user=user)
    return Response(me_payload(user))


@api_view(["POST"])
def logout_view(request):
    """Ends the session: deletes it on the server and clears the cookie."""
    audit.record(request, Action.LOGOUT)
    logout(request)
    return Response({"detail": "Logged out"})


@api_view(["GET"])
def me(request):
    """{"id", "role", and "phone" for customers or "username" for staff}. 403 when not logged in."""
    return Response(me_payload(request.user))


def lockout_response(request, original_response=None, credentials=None):
    """What django-axes returns once a username is locked out (AXES_LOCKOUT_CALLABLE)."""
    return JsonResponse(
        {"detail": "Too many failed logins. Try again in 15 minutes."},
        status=status.HTTP_429_TOO_MANY_REQUESTS,
    )
