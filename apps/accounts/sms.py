"""Pluggable OTP SMS senders.

Call sites never import a concrete backend — only `get_backend()`, which
resolves `settings.SMS_BACKEND` (a dotted class path). Swapping providers in
prod is a settings change, not a code change.
"""

from django.conf import settings
from django.utils.module_loading import import_string


class BaseSmsBackend:
    def send(self, phone: str, code: str) -> None:
        raise NotImplementedError


class ConsoleSmsBackend(BaseSmsBackend):
    """Dev default — logs the code instead of sending it."""

    def send(self, phone: str, code: str) -> None:
        print(f"[SMS -> {phone}] LogoMind tasdiqlash kodi: {code}")


class LocmemSmsBackend(BaseSmsBackend):
    """Test backend — appends to a class-level list instead of sending."""

    outbox: list[dict] = []

    def send(self, phone: str, code: str) -> None:
        LocmemSmsBackend.outbox.append({"phone": phone, "code": code})


class EskizSmsBackend(BaseSmsBackend):
    """Skeleton for Eskiz.uz — no account/credentials wired up yet.

    Fill in `send` (token auth, then POST /message/sms/send) once
    ESKIZ_EMAIL/ESKIZ_PASSWORD settings exist. Keep the interface identical
    so call sites never change.
    """

    def send(self, phone: str, code: str) -> None:
        raise NotImplementedError("Eskiz.uz integratsiyasi hali ulanmagan.")


def get_backend() -> BaseSmsBackend:
    backend_class = import_string(settings.SMS_BACKEND)
    return backend_class()
