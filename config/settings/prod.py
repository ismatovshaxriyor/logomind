"""Production settings."""

import ssl

from .base import *  # noqa: F401,F403
from .base import REDIS_URL, env

DEBUG = False
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True

CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# ── Heroku ────────────────────────────────────────────────────────
# Heroku hands out one DATABASE_URL and one REDIS_URL instead of the
# POSTGRES_* / per-service Redis vars docker-compose uses. Without them,
# nothing below applies.
if env("DATABASE_URL", default=""):
    # CONN_MAX_AGE=0: persistent connections aren't reused reliably under
    # ASGI, and Heroku Postgres essential plans cap connections at 20.
    DATABASES = {"default": {**env.db_url("DATABASE_URL"), "CONN_MAX_AGE": 0}}

if REDIS_URL.startswith("rediss://"):
    # Heroku Key-Value Store: TLS with a self-signed cert, and a single
    # logical DB shared by cache/channels/celery (their key prefixes differ).
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {"ssl_cert_reqs": None},
        }
    }
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": [{"address": REDIS_URL, "ssl_cert_reqs": None}]},
        }
    }
    CELERY_BROKER_URL = REDIS_URL
    CELERY_BROKER_USE_SSL = {"ssl_cert_reqs": ssl.CERT_NONE}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
