"""Test settings.

Inherits dev but removes external-service dependencies so the suite is
deterministic:

* in-memory cache    -> throttling state is local & cleared per test (conftest)
* fake SMS backend   -> otp codes land in a list instead of a real provider
* review login off   -> tests that want it use pytest's `settings` fixture
"""

from .dev import *  # noqa: F401,F403

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

SMS_BACKEND = "apps.accounts.sms.LocmemSmsBackend"
REVIEW_PHONE = ""
REVIEW_OTP = ""

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# The default key in dev.py is long enough for HS256; keep tests free of
# InsecureKeyLengthWarning noise.
SECRET_KEY = "test-only-secret-key-that-is-long-enough-for-hs256-signing"
