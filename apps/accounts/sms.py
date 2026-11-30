"""Pluggable OTP SMS senders, chosen by ``settings.SMS_BACKEND``.

Call sites only use :func:`send_otp`; swapping providers is a settings
change. Privacy: a backend never logs the code, and the phone only ever
appears masked.
"""

import logging

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils.module_loading import import_string

from apps.common.privacy import mask_phone

logger = logging.getLogger(__name__)

OTP_MESSAGE = "LogoMind tasdiqlash kodi: {code}. Kodni hech kimga bermang."


class SmsDeliveryError(Exception):
    """The provider could not deliver the message. Carries no phone/code."""


class BaseSmsBackend:
    def send_otp(self, phone: str, code: str) -> None:
        self.deliver(phone, OTP_MESSAGE.format(code=code))

    def deliver(self, phone: str, message: str) -> None:
        raise NotImplementedError


class ConsoleSmsBackend(BaseSmsBackend):
    """Dev: prints the full message (code included) so you can sign in.

    Outside DEBUG it degrades to a masked, code-free log line — printing
    codes in a production log would defeat the point of an OTP."""

    def deliver(self, phone: str, message: str) -> None:
        if settings.DEBUG:
            print(f"[SMS -> {phone}] {message}")  # noqa: T201 - dev only
        else:
            logger.warning(
                "ConsoleSmsBackend in use outside DEBUG; SMS to %s dropped", mask_phone(phone)
            )


class LocmemSmsBackend(BaseSmsBackend):
    """Tests: collects messages in ``outbox`` instead of sending."""

    outbox: list[dict] = []

    def send_otp(self, phone: str, code: str) -> None:
        LocmemSmsBackend.outbox.append(
            {"phone": phone, "code": code, "message": OTP_MESSAGE.format(code=code)}
        )

    def deliver(self, phone: str, message: str) -> None:
        LocmemSmsBackend.outbox.append({"phone": phone, "code": None, "message": message})


class EskizSmsBackend(BaseSmsBackend):
    """Eskiz.uz (``notify.eskiz.uz``).

    Flow: ``POST /auth/login`` -> token (valid ~30 days, cached);
    ``PATCH /auth/refresh`` renews it; ``POST /message/sms/send`` sends.
    On a 401 the token is refreshed (falling back to a fresh login) and the
    send retried once.
    """

    TOKEN_CACHE_KEY = "eskiz:token"
    TOKEN_TTL = 25 * 24 * 3600  # Eskiz tokens last 30 days; renew early.
    TIMEOUT = 10

    def __init__(self):
        self.base_url = settings.ESKIZ_BASE_URL.rstrip("/")

    # -- token handling ------------------------------------------------
    def _request(self, method: str, path: str, **kwargs):
        try:
            return requests.request(
                method, f"{self.base_url}{path}", timeout=self.TIMEOUT, **kwargs
            )
        except requests.RequestException as exc:
            # Do not chain: request exceptions can embed the URL/body.
            raise SmsDeliveryError(f"Eskiz bilan aloqa xatosi: {type(exc).__name__}") from None

    @staticmethod
    def _token_from(response) -> str:
        try:
            token = response.json()["data"]["token"]
        except (ValueError, KeyError, TypeError):
            raise SmsDeliveryError("Eskiz token javobi noto'g'ri.") from None
        return token

    def _login(self) -> str:
        if not (settings.ESKIZ_EMAIL and settings.ESKIZ_PASSWORD):
            raise SmsDeliveryError("ESKIZ_EMAIL / ESKIZ_PASSWORD o'rnatilmagan.")
        response = self._request(
            "POST",
            "/auth/login",
            data={"email": settings.ESKIZ_EMAIL, "password": settings.ESKIZ_PASSWORD},
        )
        if response.status_code != 200:
            raise SmsDeliveryError(f"Eskiz login xatosi: HTTP {response.status_code}")
        token = self._token_from(response)
        cache.set(self.TOKEN_CACHE_KEY, token, self.TOKEN_TTL)
        return token

    def _refresh(self, old_token: str) -> str:
        response = self._request(
            "PATCH", "/auth/refresh", headers={"Authorization": f"Bearer {old_token}"}
        )
        if response.status_code != 200:
            return self._login()
        token = self._token_from(response)
        cache.set(self.TOKEN_CACHE_KEY, token, self.TOKEN_TTL)
        return token

    def _token(self) -> str:
        return cache.get(self.TOKEN_CACHE_KEY) or self._login()

    # -- sending -------------------------------------------------------
    def _send(self, token: str, phone: str, message: str):
        return self._request(
            "POST",
            "/message/sms/send",
            headers={"Authorization": f"Bearer {token}"},
            data={
                "mobile_phone": phone.lstrip("+"),
                "message": message,
                "from": settings.ESKIZ_SENDER,
            },
        )

    def deliver(self, phone: str, message: str) -> None:
        token = self._token()
        response = self._send(token, phone, message)
        if response.status_code == 401:
            token = self._refresh(token)
            response = self._send(token, phone, message)
        if response.status_code != 200:
            logger.error("Eskiz SMS to %s failed: HTTP %s", mask_phone(phone), response.status_code)
            raise SmsDeliveryError(f"Eskiz SMS xatosi: HTTP {response.status_code}")


def get_backend() -> BaseSmsBackend:
    return import_string(settings.SMS_BACKEND)()


def send_otp(phone: str, code: str) -> None:
    get_backend().send_otp(phone, code)
