"""B11 — sign-in for store reviewers (App Store / Google Play review).

Reviewers cannot receive an SMS on an Uzbek number, so when BOTH
``REVIEW_PHONE`` and ``REVIEW_OTP`` are set: no SMS is sent to that phone and
that fixed code is accepted for it. If either is empty the feature does not
exist at all.
"""

from django.conf import settings

from apps.common.hashing import constant_time_equal

from .validators import normalize_phone_or_none


def is_enabled() -> bool:
    return bool(settings.REVIEW_PHONE and settings.REVIEW_OTP)


def is_review_phone(phone: str) -> bool:
    return is_enabled() and phone == normalize_phone_or_none(settings.REVIEW_PHONE)


def code_matches(code: str) -> bool:
    return is_enabled() and constant_time_equal(code, settings.REVIEW_OTP)
