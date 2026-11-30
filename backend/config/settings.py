"""Django settings for the FirstCover API.

Values come from the .env file at the repository root (see .env.example).
Auth settings follow docs/auth.md.
"""

import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
REPO_ROOT = BASE_DIR.parent

load_dotenv(REPO_ROOT / ".env")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


DEBUG = env("DJANGO_DEBUG") == "1"

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in .env")
    SECRET_KEY = "dev-only-insecure-key"

# Add the demo domain here when we deploy.
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

FRONTEND_ORIGIN = env("FRONTEND_ORIGIN", "http://localhost:5173")


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "axes",
    "accounts",
    "applications",
    "ops",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Last, so it can turn a lockout into a 429 (docs/auth.md, "Ops reviewers")
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Database: DATABASE_URL, with a relative SQLite path taken from backend/

DATABASES = {"default": dj_database_url.parse(env("DATABASE_URL", "sqlite:///db.sqlite3"))}
if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
    name = Path(DATABASES["default"]["NAME"])
    if not name.is_absolute():
        DATABASES["default"]["NAME"] = str(BASE_DIR / name)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Authentication (docs/auth.md, "Authentication")
# AxesStandaloneBackend comes first so it can refuse locked-out password logins.
# OTP verify calls OTPBackend directly rather than through authenticate(), so a
# wrong OTP never counts as an axes failure: the OTP has its own attempt limit.

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "accounts.backends.OTPBackend",
    "django.contrib.auth.backends.ModelBackend",  # ops reviewers and admin
]

# django-axes: 5 failed password logins in 15 minutes locks that username from
# that IP for 15 minutes.
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_CALLABLE = "accounts.views.lockout_response"


# Passwords (ops reviewers and admin). Customers log in with OTP and have no password.

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Sessions (docs/auth.md, "Sessions")

SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
SESSION_SAVE_EVERY_REQUEST = True
CUSTOMER_SESSION_SECONDS = 30 * 60
OPS_SESSION_SECONDS = 60 * 60


# CSRF (docs/auth.md, "CSRF")

CSRF_TRUSTED_ORIGINS = [FRONTEND_ORIGIN]
CSRF_COOKIE_HTTPONLY = False  # the app reads it to send X-CSRFToken
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG


# Django REST Framework (docs/auth.md, "How it's enforced")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/min",
        "user": "120/min",
        "chat": "20/min",
    },
}


# Internationalization

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True


# Static files (Django admin only; the React app is served by Vite or nginx)

STATIC_URL = "static/"


# FirstCover settings

UPLOAD_DIR = Path(env("UPLOAD_DIR", "./uploads"))
if not UPLOAD_DIR.is_absolute():
    UPLOAD_DIR = BASE_DIR / UPLOAD_DIR

OTP_DEMO_MODE = env("OTP_DEMO_MODE", "1") == "1"
OTP_TTL_SECONDS = 5 * 60
OTP_MAX_ATTEMPTS = 5
OTP_REQUEST_LIMIT = 3  # per phone number ...
OTP_REQUEST_WINDOW_SECONDS = 15 * 60  # ... in this many seconds

AI_SERVICE_URL = env("AI_SERVICE_URL", "http://127.0.0.1:8001")
AI_SERVICE_TOKEN = env("AI_SERVICE_TOKEN")


# Logging: show our own INFO lines (the demo OTP code) in the runserver console.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "accounts": {"handlers": ["console"], "level": "INFO"},
    },
}
