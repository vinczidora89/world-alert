"""Settings. Every deployment-specific value comes from an env var (design.md §11)."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str) -> list[str]:
    return [p.strip() for p in os.environ.get(name, default).split(",") if p.strip()]


DEBUG = env_bool("DJANGO_DEBUG", True)

# Dev-only key; startup refuses it when DEBUG is off (next lines), so bandit B105 is a known false positive.
_DEV_SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"  # nosec B105
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", _DEV_SECRET_KEY)
if not DEBUG and SECRET_KEY == _DEV_SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when DJANGO_DEBUG is off.")

# Deploy hardening. Cookies are secure whenever DEBUG is off. The redirect and HSTS depend on where
# TLS terminates, so they are env-driven: HSTS stays off (0) until the deployment opts in.
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", not DEBUG)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))
# Also deployment choices (they affect every subdomain / the browser preload list), so off unless opted in (C-032).
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "alerts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "worldalert.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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

WSGI_APPLICATION = "worldalert.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("WORLD_ALERT_DB", str(BASE_DIR / "db.sqlite3")),
        "OPTIONS": {
            # IMMEDIATE takes the write lock when a transaction starts, so the
            # conditional claim in dispatch() and concurrent ingest runs wait
            # (up to `timeout` seconds) instead of failing midway with "database is locked".
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/alerts/"
LOGOUT_REDIRECT_URL = "/accounts/login/"

# Email: console backend unless EMAIL_BACKEND is set. Django's test runner swaps in locmem.
# Django 6.1 warns (RemovedInDjango2028Warning) for EMAIL_* settings that are defined at all,
# so only the ones present in the environment are set. Moving to MAILERS is a later cleanup.
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
for _name in ("EMAIL_HOST", "EMAIL_PORT", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD", "EMAIL_USE_TLS"):
    if _name in os.environ:
        _value = os.environ[_name]
        globals()[_name] = (
            int(_value) if _name == "EMAIL_PORT" else env_bool(_name, False) if _name == "EMAIL_USE_TLS" else _value
        )
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "world-alert@example.com")

# World Alert
WORLD_ALERT_EMAIL_DOMAIN = os.environ.get("WORLD_ALERT_EMAIL_DOMAIN", "example.com").lower()
WORLD_ALERT_SLACK_ALLOWED_HOSTS = env_list("WORLD_ALERT_SLACK_ALLOWED_HOSTS", "hooks.slack.com")
WORLD_ALERT_USGS_LIVE = env_bool("WORLD_ALERT_USGS_LIVE", False)
WORLD_ALERT_USGS_URL = os.environ.get(
    "WORLD_ALERT_USGS_URL",
    "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson",
)
WORLD_ALERT_MAX_ATTEMPTS = int(os.environ.get("WORLD_ALERT_MAX_ATTEMPTS", "3"))
WORLD_ALERT_HTTP_TIMEOUT = float(os.environ.get("WORLD_ALERT_HTTP_TIMEOUT", "5"))

# `manage.py seed` only. Obvious dev placeholders, never used for anything real.
# Empty counts as unset, so an empty line in .env never yields an empty password (R-016).
SEED_DEV_PASSWORDS = {"admin": "dev-admin-change-me", "user": "dev-user-change-me"}
WORLD_ALERT_SEED_ADMIN_PASSWORD = os.environ.get("WORLD_ALERT_SEED_ADMIN_PASSWORD") or SEED_DEV_PASSWORDS["admin"]  # scrub: allow
WORLD_ALERT_SEED_USER_PASSWORD = os.environ.get("WORLD_ALERT_SEED_USER_PASSWORD") or SEED_DEV_PASSWORDS["user"]  # scrub: allow

# Python logging: one INFO line per ingest/dispatch run (design §11, R-019).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"alerts": {"handlers": ["console"], "level": os.environ.get("WORLD_ALERT_LOG_LEVEL", "INFO")}},
}
