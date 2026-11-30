from django.urls import path

from . import views

urlpatterns = [
    path("csrf", views.csrf, name="auth-csrf"),
    path("otp/request", views.otp_request, name="auth-otp-request"),
    path("otp/verify", views.otp_verify, name="auth-otp-verify"),
    path("phone-login", views.phone_login, name="auth-phone-login"),
    path("login", views.ops_login, name="auth-login"),
    path("logout", views.logout_view, name="auth-logout"),
    path("me", views.me, name="auth-me"),
]
