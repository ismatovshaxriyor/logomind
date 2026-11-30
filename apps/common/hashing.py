"""Keyed hashes for short-lived secrets (OTP codes, invite codes).

A 6-digit OTP or an 8-hex-char invite code has too little entropy for a
plain SHA-256 to protect it — anyone holding a database dump could brute
force it in a blink. An HMAC keyed with ``SECRET_KEY`` (which never lives in
the database) makes a dump alone useless. ``purpose`` separates the
namespaces so a code of one kind can never match a hash of another.
"""

import hashlib
import hmac

from django.conf import settings


def keyed_hash(purpose: str, value: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(), f"{purpose}:{value}".encode(), hashlib.sha256
    ).hexdigest()


def constant_time_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
