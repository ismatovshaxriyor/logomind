"""
LogoMind — base settings.

Shared across dev/prod/test. Environment-driven via django-environ; every
secret comes from the environment, never from this file.

Context for anyone reading this file cold: SQLite on the child's device is
the source of truth; this API is a backup channel, never a merge point. See
docs/contract/backend-map.md for the rules that shaped these settings.
"""

from datetime import timedelta
from pathlib import Path

import environ

# config/settings/base.py -> config/settings -> config -> <project root>
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["*"]),
    CORS_ALLOWED_ORIGINS=(list, []),
    CORS_ALLOW_ALL_ORIGINS=(bool, False),
)

env_file = BASE_DIR / ".env"
if env_file.exists():
    env.read_env(str(env_file))

# ── Core ──────────────────────────────────────────────────────────
# No default for SECRET_KEY: a missing key must fail loudly, not silently
# fall back to a value that is public in the repository. dev.py / test.py
# provide their own throwaway keys.
SECRET_KEY = env("SECRET_KEY", default="")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

# ── Applications ──────────────────────────────────────────────────
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
]

LOCAL_APPS = [
    "apps.common",
    "apps.accounts",
    "apps.children",
    "apps.content",
    "apps.progress",
    "apps.clinical",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# ── Database ──────────────────────────────────────────────────────
# DATABASE_URL (Heroku and friends) wins; otherwise the POSTGRES_* variables
# docker-compose uses.
if env("DATABASE_URL", default=""):
    DATABASES = {"default": env.db_url("DATABASE_URL")}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", default="logomind"),
            "USER": env("POSTGRES_USER", default="logomind"),
            "PASSWORD": env("POSTGRES_PASSWORD", default="logomind"),
            "HOST": env("POSTGRES_HOST", default="db"),
            "PORT": env("POSTGRES_PORT", default="5432"),
        }
    }
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)

# ── Cache ─────────────────────────────────────────────────────────
# Throttling counters live in the database cache — no Redis. The table is
# created by `manage.py createcachetable` (the entrypoint / Heroku release
# phase run it; it is idempotent).
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

# ── Auth ──────────────────────────────────────────────────────────
# Email OR phone identifies an account — see apps.accounts.models.User for why
# both are nullable (parents frequently have no email, sign in by phone OTP).
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ── i18n ──────────────────────────────────────────────────────────
# Django ships an Uzbek catalogue; DRF does not, so DRF's own messages are
# translated in apps.common.errors.
LANGUAGE_CODE = "uz"
# The wire format is UTC ("...Z", as in docs/contract); DRF renders datetimes
# in TIME_ZONE. Calendar-day logic (B1 ?from=/?to=, days_practised) uses
# LOCAL_TIME_ZONE — the families' day, not UTC's.
TIME_ZONE = "UTC"
LOCAL_TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

# ── Static ────────────────────────────────────────────────────────
# No MEDIA_ROOT/MEDIA_URL: this app deliberately never stores uploaded files.
# Children have no avatar column/endpoint — photographs of minors stay on the
# device (see docs/contract/backend-map.md "Column rules that are not obvious").
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── DRF ───────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.DefaultPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.errors.exception_handler",
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "1000/min",
        "login": "10/min",
        "register": "5/min",
        "otp_request": "5/min",
        "otp_verify": "15/min",
        "invite_redeem": "10/min",
        "recording_upload": "300/hour",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("JWT_ACCESS_MINUTES", default=60)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("JWT_REFRESH_DAYS", default=14)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "LogoMind API",
    "DESCRIPTION": (
        "LogoMind backend — a backup/sync channel for an offline-first speech "
        "therapy app. SQLite on-device is the source of truth; progress flows "
        "device -> server only, content flows server -> device only."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "PREPROCESSING_HOOKS": ["apps.common.openapi.exclude_api_root"],
    # Fixes tag order/grouping in Swagger UI to match
    # docs/contract/README.md's "Bo'limlar" table.
    "TAGS": [
        {"name": "System", "description": "Sog'liq tekshiruvi."},
        {"name": "Auth", "description": "Ro'yxatdan o'tish, kirish, telefon OTP, JWT, profil."},
        {
            "name": "Children",
            "description": "Bolalarni push qilish, o'chirish, invite/redeem/access, caseload.",
        },
        {"name": "Content", "description": "Joriy kontent paketi va mashqlar (faqat o'qish)."},
        {
            "name": "Progress sync",
            "description": "Sessiya/javob/mukofot/baholash push (faqat yozish, device -> server).",
        },
        {
            "name": "Progress read",
            "description": "Logoped/ota-ona uchun bolaning natijalarini o'qish (sessiyalar, mukofotlar, baholash, summary).",
        },
        {
            "name": "Recordings",
            "description": "Bolaning ovoz yozuvlari (yuklash — can_write, o'qish — imzolangan havola).",
        },
        {
            "name": "Clinical",
            "description": "Topshiriqlar (assignments) va seans eslatmalari (session notes).",
        },
    ],
}

# ── CORS ──────────────────────────────────────────────────────────
CORS_ALLOW_ALL_ORIGINS = env("CORS_ALLOW_ALL_ORIGINS")
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True

# ── SMS (phone OTP for parents) ────────────────────────────────────
# Pluggable: dev prints the code, tests collect it in memory, prod talks to
# Eskiz.uz. See apps.accounts.sms.
SMS_BACKEND = env("SMS_BACKEND", default="apps.accounts.sms.ConsoleSmsBackend")
OTP_TTL_SECONDS = env.int("OTP_TTL_SECONDS", default=300)
OTP_MAX_ATTEMPTS = env.int("OTP_MAX_ATTEMPTS", default=5)

ESKIZ_EMAIL = env("ESKIZ_EMAIL", default="")
ESKIZ_PASSWORD = env("ESKIZ_PASSWORD", default="")
ESKIZ_SENDER = env("ESKIZ_SENDER", default="4546")
ESKIZ_BASE_URL = env("ESKIZ_BASE_URL", default="https://notify.eskiz.uz/api")

# ── App Review login (B11) ─────────────────────────────────────────
# When BOTH are set, no SMS is sent to REVIEW_PHONE and REVIEW_OTP is
# accepted for it, so Apple/Google reviewers can sign in. Either one empty
# -> the feature does not exist. See apps.accounts.review.
REVIEW_PHONE = env("REVIEW_PHONE", default="")
REVIEW_OTP = env("REVIEW_OTP", default="")

# ── Media archives (B2) ────────────────────────────────────────────
# Zip archives are plain files that Caddy serves from PACKS_DIR at
# PACKS_BASE_URL (e.g. https://api.example.uz/packs). Django never serves or
# accepts them; `manage.py publish_media` only records url/size/hash.
PACKS_DIR = Path(env("PACKS_DIR", default=str(BASE_DIR / "packs")))
PACKS_BASE_URL = env("PACKS_BASE_URL", default="").rstrip("/")

# ── Voice recordings (B9) ──────────────────────────────────────────
# A child's voice is the most sensitive thing this service holds. Files live
# on the server's own disk in RECORDINGS_DIR — never under a public URL and
# never in MEDIA_ROOT (which does not exist). They are served only through a
# short-lived signed link, deleted with the child/account (B10), and purged
# after RECORDINGS_RETENTION_DAYS by `manage.py purge_expired`.
# Off switch for hosts without a persistent disk (Heroku dynos): an upload
# there would be acknowledged and then lost on the next restart, and the app
# deletes what it believes was delivered. Disabled -> uploads answer 503 and
# the recording stays on the device.
RECORDINGS_ENABLED = env.bool("RECORDINGS_ENABLED", default=True)
RECORDINGS_DIR = Path(env("RECORDINGS_DIR", default=str(BASE_DIR / "recordings_data")))
RECORDINGS_MAX_BYTES = env.int("RECORDINGS_MAX_BYTES", default=1024 * 1024)
RECORDINGS_MAX_DURATION_MS = env.int("RECORDINGS_MAX_DURATION_MS", default=120_000)
RECORDINGS_MAX_PER_CHILD = env.int("RECORDINGS_MAX_PER_CHILD", default=1000)
RECORDINGS_RETENTION_DAYS = env.int("RECORDINGS_RETENTION_DAYS", default=180)
RECORDING_URL_TTL_SECONDS = env.int("RECORDING_URL_TTL_SECONDS", default=600)

# ── Invites (child_access) ─────────────────────────────────────────
INVITE_TTL_MINUTES = env.int("INVITE_TTL_MINUTES", default=60)

# ── Domain constants ────────────────────────────────────────────────
SESSION_NOTE_MAX_LENGTH = 4000

# ── Logging ───────────────────────────────────────────────────────
# Privacy: phone numbers are masked in every line that reaches the console
# (apps.common.privacy), request bodies are never logged, and SQL (whose
# parameters would carry names/phones) is kept out of the logs.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "redacted": {
            "()": "apps.common.privacy.RedactingFormatter",
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        }
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "redacted"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        # Replaces Django's default "django" logger wiring so that everything
        # goes through the redacting console handler, and only once.
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.db.backends": {"level": "INFO"},
    },
}
