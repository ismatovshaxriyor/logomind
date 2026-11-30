"""System checks for the App Review login (B11) settings."""

import re

from django.conf import settings
from django.core.checks import Error, Warning, register

from .validators import normalize_phone_or_none


@register()
def check_review_login(app_configs, **kwargs):
    phone, otp = settings.REVIEW_PHONE, settings.REVIEW_OTP
    problems = []
    if bool(phone) != bool(otp):
        problems.append(
            Warning(
                "REVIEW_PHONE va REVIEW_OTP faqat ikkalasi ham o'rnatilganda ishlaydi; "
                "hozir review login o'chiq.",
                id="accounts.W001",
            )
        )
    if phone and otp:
        if normalize_phone_or_none(phone) is None:
            problems.append(
                Error("REVIEW_PHONE xalqaro formatda bo'lishi kerak.", id="accounts.E001")
            )
        if not re.fullmatch(r"\d{6}", otp):
            problems.append(
                Error("REVIEW_OTP aynan 6 ta raqam bo'lishi kerak.", id="accounts.E002")
            )
    return problems
