"""
LogoMind — base settings.

Shared across dev/prod/test. Environment-driven via django-environ.

Context for anyone reading this file cold: this backend replaces a Supabase
project. SQLite on the child's device is the source of truth; this API is a
backup channel, never a merge point. See BACKEND_SETUP.md and the original
"Backend map" spec (kept in docs/) for the rules that shaped these settings.
"""

from datetime import timedelta
from pathlib import Path

import environ

# config/settings/base.py -> config/settings -> config -> <project root>
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    SECRET_KEY=(str, "insecure-dev-key-change-me"),
    ALLOWED_HOSTS=(list, ["*"]),
    CORS_ALLOWED_ORIGINS=(list, []),
    CORS_ALLOW_ALL_ORIGINS=(bool, True),
)

env_file = BASE_DIR / ".env"
if env_file.exists():
    env.read_env(str(env_file))

# ── Core ──────────────────────────────────────────────────────────
SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

# ── Applications ──────────────────────────────────────────────────
DJANGO_APPS = [
    "daphne",  # must precede staticfiles for ASGI runserver
    "jazzmin",  # must precede django.contrib.admin (overrides admin templates)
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
    "django_filters",
    "drf_spectacular",
    "channels",
    "django_celery_beat",
    "django_celery_results",
    "auditlog",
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
    # Captures the acting user on audited model changes (must follow auth).
    "auditlog.middleware.AuditlogMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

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
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", default="logomind"),
        "USER": env("POSTGRES_USER", default="logomind"),
        "PASSWORD": env("POSTGRES_PASSWORD", default="logomind"),
        "HOST": env("POSTGRES_HOST", default="db"),
        "PORT": env("POSTGRES_PORT", default="5432"),
        "CONN_MAX_AGE": 60,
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
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

# ── Static ────────────────────────────────────────────────────────
# No MEDIA_ROOT/MEDIA_URL: this app deliberately never stores uploaded files.
# Children have no avatar column/endpoint — photographs of minors stay on the
# device (see docs/backend-map.md "Column rules that are not obvious").
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── DRF ───────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.DefaultPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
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
    # Fixes tag order/grouping in Swagger UI to match docs/README.md's
    # "Bo'limlar" table — without this, tags are inferred from URL path
    # segments and fragment inconsistently (e.g. "sync", "invites",
    # "caseload" as separate tags instead of one "Children" tag).
    "TAGS": [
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
            "name": "Clinical",
            "description": "Topshiriqlar (assignments) va seans eslatmalari (session notes).",
        },
    ],
}

# ── CORS ──────────────────────────────────────────────────────────
CORS_ALLOW_ALL_ORIGINS = env("CORS_ALLOW_ALL_ORIGINS")
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True

# ── Redis / Channels / Celery ─────────────────────────────────────
# Celery only carries OTP SMS delivery (and later, content import jobs) —
# nothing on the progress-sync path depends on it being up. Channels carries
# a same-account WebSocket notification stream (apps.common.consumers) —
# purely a convenience layered on top of sync, never a substitute for it.
REDIS_URL = env("REDIS_URL", default="redis://redis:6379/0")

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [env("CHANNELS_REDIS_URL", default="redis://redis:6379/3")]},
    }
}

CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://redis:6379/1")
CELERY_RESULT_BACKEND = "django-db"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
# true -> `.delay()` runs inline, no worker needed (Heroku runs without a
# worker dyno; one OTP SMS call is cheap enough to do in-request).
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("CACHE_REDIS_URL", default="redis://redis:6379/2"),
    }
}

# ── SMS (phone OTP for parents) ────────────────────────────────────
# Pluggable so prod can point at a real provider (e.g. Eskiz.uz) without
# touching call sites — see apps.accounts.sms.
SMS_BACKEND = env("SMS_BACKEND", default="apps.accounts.sms.ConsoleSmsBackend")
OTP_TTL_SECONDS = env.int("OTP_TTL_SECONDS", default=300)
OTP_MAX_ATTEMPTS = env.int("OTP_MAX_ATTEMPTS", default=5)

# ── Invites (child_access) ─────────────────────────────────────────
INVITE_TTL_MINUTES = env.int("INVITE_TTL_MINUTES", default=60)

# ── Domain constants ────────────────────────────────────────────────
SESSION_NOTE_MAX_LENGTH = 4000

# ── Audit log (django-auditlog) ───────────────────────────────────
# Who-changed-what for the tables where that matters clinically/legally —
# not the high-volume progress-sync tables (sessions/answers), which are
# already an immutable device -> server log by construction. Browse entries
# in the admin under "Auditlog -> Log entries".
AUDITLOG_INCLUDE_TRACKING_MODELS = (
    {"model": "accounts.User", "exclude_fields": ["password", "last_login"]},
    "children.Child",
    "children.ChildAccess",
    "children.ChildInvite",
    "clinical.Assignment",
    "clinical.SessionNote",
    "content.ContentPack",
    "content.Exercise",
)

# ── Jazzmin admin theme ───────────────────────────────────────────
JAZZMIN_SETTINGS = {
    "site_title": "LogoMind admin",
    "site_header": "LogoMind",
    "site_brand": "LogoMind",
    "site_logo": None,
    "welcome_sign": "LogoMind boshqaruv paneliga xush kelibsiz",
    "copyright": "LogoMind",
    "search_model": ["accounts.User", "children.Child", "clinical.Assignment"],
    "topmenu_links": [
        {"name": "Bosh sahifa", "url": "admin:index", "permissions": ["auth.view_user"]},
        {"name": "API hujjatlari", "url": "/api/docs/", "new_window": True},
        {"name": "Foydalanuvchilar", "model": "accounts.User"},
    ],
    "show_sidebar": True,
    "navigation_expanded": True,
    "order_with_respect_to": ["accounts", "children", "content", "progress", "clinical"],
    "icons": {
        "auth": "fas fa-users-cog",
        "auth.Group": "fas fa-users",
        "accounts.User": "fas fa-user",
        "children.Child": "fas fa-child",
        "children.ChildDiagnosis": "fas fa-notes-medical",
        "children.ChildAccess": "fas fa-user-shield",
        "children.ChildInvite": "fas fa-envelope-open-text",
        "content.ContentPack": "fas fa-box-open",
        "content.Exercise": "fas fa-puzzle-piece",
        "progress.Session": "fas fa-stopwatch",
        "progress.Reward": "fas fa-star",
        "progress.Assessment": "fas fa-clipboard-check",
        "clinical.Assignment": "fas fa-tasks",
        "clinical.SessionNote": "fas fa-sticky-note",
        "auditlog.LogEntry": "fas fa-clipboard-list",
        "django_celery_beat.PeriodicTask": "fas fa-clock",
        "django_celery_beat.IntervalSchedule": "fas fa-hourglass-half",
        "django_celery_beat.CrontabSchedule": "fas fa-calendar-alt",
        "django_celery_beat.SolarSchedule": "fas fa-sun",
        "django_celery_beat.ClockedSchedule": "fas fa-stopwatch-20",
        "django_celery_results.TaskResult": "fas fa-list-check",
        "django_celery_results.GroupResult": "fas fa-layer-group",
        "token_blacklist.OutstandingToken": "fas fa-key",
        "token_blacklist.BlacklistedToken": "fas fa-ban",
    },
    "default_icon_parents": "fas fa-chevron-circle-right",
    "default_icon_children": "fas fa-circle",
    "related_modal_active": True,
    "language_chooser": False,
}

JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False,
    "footer_small_text": False,
    "body_small_text": False,
    "brand_small_text": False,
    "brand_colour": "navbar-navy",
    "accent": "accent-primary",
    "navbar": "navbar-navy navbar-dark",
    "no_navbar_border": False,
    "navbar_fixed": True,
    "layout_boxed": False,
    "footer_fixed": False,
    "sidebar_fixed": True,
    "sidebar": "sidebar-dark-primary",
    "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False,
    "sidebar_nav_child_indent": True,
    "sidebar_nav_compact_style": False,
    "sidebar_nav_legacy_style": False,
    "sidebar_nav_flat_style": False,
    "theme": "default",
    "dark_mode_theme": "darkly",
    "button_classes": {
        "primary": "btn-primary",
        "secondary": "btn-secondary",
        "info": "btn-info",
        "warning": "btn-warning",
        "danger": "btn-danger",
        "success": "btn-success",
    },
}
