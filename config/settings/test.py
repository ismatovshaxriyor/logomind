"""Test settings.

Inherits dev but removes external-service dependencies so the suite runs
anywhere (no Redis needed) and is deterministic:

* in-memory cache    -> throttling state is local & cleared per test (conftest)
* eager Celery       -> `.delay()` runs inline, no broker required
* fake SMS backend   -> otp codes land in a list instead of a real provider
"""

from .dev import *  # noqa: F401,F403

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

SMS_BACKEND = "apps.accounts.sms.LocmemSmsBackend"

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
