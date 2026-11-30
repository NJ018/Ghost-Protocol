"""Role checks for DRF views (docs/auth.md, "How it's enforced").

Group membership is read from the database on every request, so removing
someone from a group takes effect on their next request.
"""

from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission


class IsCustomer(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.groups.filter(name="customer").exists()


class IsOpsReviewer(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and (user.is_superuser or user.groups.filter(name="ops_reviewer").exists())


class CsrfProtected(BasePermission):
    """Check CSRF even when nobody is logged in yet.

    DRF only checks CSRF for logged-in sessions, so the login views would skip
    it. This runs the same check DRF uses, which gives the same JSON
    "CSRF Failed: ..." 403 as everywhere else (docs/auth.md, "CSRF").
    """

    def has_permission(self, request, view):
        SessionAuthentication().enforce_csrf(request)
        return True
