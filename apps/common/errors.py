"""Uzbek error messages.

Django ships an Uzbek catalogue (``LANGUAGE_CODE = "uz"``); DRF does not, so
its field messages and its API exceptions are translated here. Message text
is part of the contract (docs/contract) — the app shows ``detail`` as is.
"""

from rest_framework import fields, relations, serializers
from rest_framework.views import exception_handler as drf_exception_handler

# ── API exceptions, keyed by DRF error code ───────────────────────
DETAIL_BY_CODE = {
    "not_authenticated": "Autentifikatsiya ma'lumotlari taqdim etilmagan.",
    "authentication_failed": "Autentifikatsiya ma'lumotlari noto'g'ri.",
    "permission_denied": "Bu amalni bajarishga ruxsatingiz yo'q.",
    "not_found": "Topilmadi.",
    "method_not_allowed": "Bu usul (method) ruxsat etilmagan.",
    "not_acceptable": "So'ralgan format qo'llab-quvvatlanmaydi.",
    "unsupported_media_type": "Bu kontent turi qo'llab-quvvatlanmaydi.",
}

# Library-generated English text (SimpleJWT, the JSON parser's own message)
# that is always replaced.
JWT_DETAIL_BY_CODE = {
    "parse_error": "So'rov tanasi noto'g'ri shaklda.",
    "token_not_valid": "Token yaroqsiz yoki muddati o'tgan.",
    "user_not_found": "Foydalanuvchi topilmadi.",
    "user_inactive": "Foydalanuvchi faol emas.",
    "bad_authorization_header": "Authorization sarlavhasi noto'g'ri.",
}


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None or not isinstance(response.data, dict):
        return response

    code = getattr(exc, "default_code", None)
    if code == "throttled":
        wait = getattr(exc, "wait", None)
        seconds = int(wait) + 1 if wait else 60
        response.data = {
            "detail": f"So'rovlar juda ko'p. {seconds} soniyadan keyin qayta urinib ko'ring."
        }
    elif "detail" in response.data:
        detail_code = getattr(response.data["detail"], "code", code)
        if detail_code in JWT_DETAIL_BY_CODE:
            # simplejwt's InvalidToken also carries a `messages` list with
            # English text and token internals; drop it.
            response.data = {"detail": JWT_DETAIL_BY_CODE[detail_code]}
        elif code in DETAIL_BY_CODE and str(exc.detail) == str(exc.default_detail):
            # Only DRF's stock English text is replaced; a view's own
            # (already Uzbek) message must survive.
            response.data = {"detail": DETAIL_BY_CODE[code]}
    return response


# ── Serializer field messages ─────────────────────────────────────
_MESSAGES = {
    fields.Field: {
        "required": "Bu maydon majburiy.",
        "null": "Bu maydon bo'sh (null) bo'lishi mumkin emas.",
    },
    fields.BooleanField: {"invalid": "To'g'ri/noto'g'ri (true/false) qiymati kerak."},
    fields.CharField: {
        "invalid": "To'g'ri matn kiriting.",
        "blank": "Bu maydon bo'sh bo'lishi mumkin emas.",
        "max_length": "Bu maydon {max_length} belgidan oshmasligi kerak.",
        "min_length": "Bu maydon kamida {min_length} belgidan iborat bo'lishi kerak.",
    },
    fields.EmailField: {"invalid": "To'g'ri email manzil kiriting."},
    fields.IntegerField: {
        "invalid": "To'g'ri butun son kiriting.",
        "max_value": "Qiymat {max_value} dan oshmasligi kerak.",
        "min_value": "Qiymat kamida {min_value} bo'lishi kerak.",
        "max_string_length": "Son juda katta.",
    },
    fields.UUIDField: {"invalid": "To'g'ri UUID kiriting."},
    fields.DateField: {
        "invalid": "Sana noto'g'ri formatda. Quyidagi formatlardan birini ishlating: {format}.",
        "datetime": "Sana kerak, sana-vaqt berildi.",
    },
    fields.DateTimeField: {
        "invalid": "Sana-vaqt noto'g'ri formatda. Quyidagi formatlardan birini ishlating: {format}.",
        "date": "Sana-vaqt kerak, sana berildi.",
        "make_aware": "'{timezone}' vaqt mintaqasi uchun sana-vaqt mavjud emas.",
        "overflow": "Sana-vaqt qiymati diapazondan tashqarida.",
    },
    fields.ChoiceField: {"invalid_choice": "\"{input}\" to'g'ri tanlov emas."},
    fields.ListField: {
        "not_a_list": "Ro'yxat (array) kutilgan edi, '{input_type}' keldi.",
        "empty": "Ro'yxat bo'sh bo'lishi mumkin emas.",
        "min_length": "Ro'yxatda kamida {min_length} element bo'lishi kerak.",
        "max_length": "Ro'yxatda {max_length} tadan ortiq element bo'lmasligi kerak.",
    },
    fields.DictField: {
        "not_a_dict": "Obyekt (dictionary) kutilgan edi, '{input_type}' keldi.",
        "empty": "Obyekt bo'sh bo'lishi mumkin emas.",
    },
    fields.JSONField: {"invalid": "To'g'ri JSON kiriting."},
    relations.PrimaryKeyRelatedField: {
        "required": "Bu maydon majburiy.",
        "does_not_exist": 'Obyekt topilmadi: "{pk_value}".',
        "incorrect_type": "Noto'g'ri tur. Kutilgan: pk qiymati, kelgan: {data_type}.",
    },
    serializers.Serializer: {
        "invalid": "Noto'g'ri ma'lumot. Obyekt (dictionary) kutilgan edi, {datatype} keldi."
    },
    serializers.ListSerializer: {
        "not_a_list": "Ro'yxat (array) kutilgan edi, '{input_type}' keldi.",
        "empty": "Ro'yxat bo'sh bo'lishi mumkin emas.",
    },
}


def install_uzbek_field_messages() -> None:
    """Patch DRF's class-level ``default_error_messages`` in place.

    Field instances merge these dicts along the MRO at ``__init__`` time, so
    updating the class dicts once at startup translates every serializer —
    ours and the ones DRF builds for us (ModelSerializer)."""
    for field_class, messages in _MESSAGES.items():
        field_class.default_error_messages.update(messages)
