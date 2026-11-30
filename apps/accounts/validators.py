"""Phone number normalization for OTP sign-in.

Kept intentionally loose (not tied to one country) — parents sign in from
anywhere, and the only thing that matters is a stable, comparable key.
"""

import re

from rest_framework import serializers

PHONE_RE = re.compile(r"^\+\d{9,15}$")


def normalize_phone(value: str) -> str:
    value = re.sub(r"[\s\-()]", "", value.strip())
    if not PHONE_RE.match(value):
        raise serializers.ValidationError(
            "Telefon raqami xalqaro formatda bo'lishi kerak, masalan: +998901234567."
        )
    return value


def normalize_phone_or_none(value: str) -> str | None:
    """Like :func:`normalize_phone` but for trusted config values."""
    try:
        return normalize_phone(value)
    except serializers.ValidationError:
        return None
