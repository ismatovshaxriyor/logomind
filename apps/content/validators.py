"""Validation of an exercise ``document`` — the only thing a content author
can get wrong. Used by ``import_content`` and by the admin form."""

import re

from django.conf import settings
from django.core.exceptions import ValidationError


def validate_document(doc) -> None:
    errors = []
    if not isinstance(doc, dict):
        raise ValidationError("Mashq hujjati obyekt (JSON object) bo'lishi kerak.")

    module_code = doc.get("module_code", "")
    if not isinstance(module_code, str) or len(module_code) > 50:
        errors.append("module_code matn bo'lishi va 50 belgidan oshmasligi kerak.")

    level = doc.get("level")
    if level is not None and (
        isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 4
    ):
        errors.append("level 1 dan 4 gacha butun son bo'lishi kerak.")

    diagnoses = doc.get("diagnoses", [])
    if not isinstance(diagnoses, list) or not all(
        isinstance(d, str) and len(d) <= 100 for d in diagnoses
    ):
        errors.append("diagnoses matnlar ro'yxati bo'lishi kerak.")

    age = doc.get("age_months")
    if age is not None:
        if not isinstance(age, dict):
            errors.append("age_months {min, max} obyekti bo'lishi kerak.")
        else:
            low, high = age.get("min"), age.get("max")
            for name, value in (("min", low), ("max", high)):
                if value is not None and (
                    isinstance(value, bool) or not isinstance(value, int) or value < 0
                ):
                    errors.append(f"age_months.{name} manfiy bo'lmagan butun son bo'lishi kerak.")
            if (
                isinstance(low, int)
                and isinstance(high, int)
                and not isinstance(low, bool)
                and not isinstance(high, bool)
                and low > high
            ):
                errors.append("age_months.min max'dan katta bo'lmasligi kerak.")

    if errors:
        raise ValidationError(errors)


ARCHIVE_NAMES = ("media", "audio_uz", "audio_ru", "audio_en")
CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def validate_archives(value) -> None:
    """``ContentPack.archives``: ``{name: {url, size_bytes, checksum}}`` for the
    names in :data:`ARCHIVE_NAMES` — the client verifies size and hash after
    download, so a malformed entry here would only surface on a phone."""
    if not isinstance(value, dict):
        raise ValidationError("archives obyekt bo'lishi kerak.")
    errors = []
    for name, entry in value.items():
        if name not in ARCHIVE_NAMES:
            errors.append(f"{name}: noma'lum arxiv (ruxsat: {', '.join(ARCHIVE_NAMES)}).")
            continue
        if not isinstance(entry, dict) or set(entry) != {"url", "size_bytes", "checksum"}:
            errors.append(f"{name}: {{url, size_bytes, checksum}} bo'lishi kerak.")
            continue
        url, size, checksum = entry["url"], entry["size_bytes"], entry["checksum"]
        schemes = ("https://", "http://") if settings.DEBUG else ("https://",)
        if not isinstance(url, str) or not url.startswith(schemes) or len(url) > 500:
            errors.append(f"{name}.url https:// bilan boshlanadigan URL bo'lishi kerak.")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            errors.append(f"{name}.size_bytes manfiy bo'lmagan butun son bo'lishi kerak.")
        if not isinstance(checksum, str) or not CHECKSUM_RE.match(checksum):
            errors.append(f"{name}.checksum 'sha256:<64 hex>' ko'rinishida bo'lishi kerak.")
    if errors:
        raise ValidationError(errors)
