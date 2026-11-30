"""Keeping personal data out of logs.

LogoMind is an app for small children. A phone number, an OTP, an invite
code, a child's name or a clinician's note must never reach a log line.

Two layers:

* the code simply never logs those values (and request bodies are never
  logged) — this is the real protection, enforced by tests;
* ``RedactingFormatter`` is defence in depth for what slips through anyway
  (an exception message such as a Postgres ``Key (phone)=(+998...) already
  exists``): every phone number in the final formatted line, traceback
  included, is masked.
"""

import logging
import re

# +998901234567 (international) or 998901234567 (as Eskiz wants it).
_PHONE_RE = re.compile(r"(?<![\w])(\+\d{9,15}|998\d{9})(?!\d)")


def mask_phone(phone: str) -> str:
    """``+998901234567`` -> ``+99890***4567``."""
    digits = str(phone)
    if len(digits) < 11:
        return "***"
    return f"{digits[:6]}***{digits[-4:]}"


# Signed download links carry their credential in the query string (B9).
_TOKEN_RE = re.compile(r"([?&]token=)[^&\s\"']+")


def redact(text: str) -> str:
    text = _PHONE_RE.sub(lambda m: mask_phone(m.group(0)), text)
    return _TOKEN_RE.sub(r"\1***", text)


class RedactingFormatter(logging.Formatter):
    """Masks phone numbers in the whole formatted record, traceback included."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))
