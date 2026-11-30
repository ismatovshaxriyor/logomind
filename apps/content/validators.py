"""Validation of an exercise ``document`` — the only thing a content author
can get wrong. Used by ``import_content`` and by the admin form."""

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
