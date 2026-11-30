"""Where recording files live and how they are named.

Layout: ``<RECORDINGS_DIR>/<child uuid>/<recording uuid>.m4a``. The path is
built from two UUIDs only — no client-supplied string ever reaches the
filesystem, so there is nothing to traverse.
"""

import contextlib
import os
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.db import transaction

SIGNING_SALT = "logomind.recording-file"


def path_for(recording) -> Path:
    return Path(settings.RECORDINGS_DIR) / str(recording.child_id) / f"{recording.id}.m4a"


def is_audio(head: bytes) -> bool:
    """An MP4/M4A container starts with an ``ftyp`` box (size, then the tag)."""
    return len(head) >= 12 and head[4:8] == b"ftyp"


def write(recording, chunks) -> None:
    """Write atomically: a half-written file is never visible under its name."""
    path = path_for(recording)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".part")
    try:
        with open(tmp, "wb") as out:
            for chunk in chunks:
                out.write(chunk)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        path.parent.rmdir()  # only succeeds when it is the child's last file


def remove_after_commit(recording) -> None:
    """Called from ``post_delete``: the file goes only if the delete commits."""
    path = path_for(recording)
    transaction.on_commit(lambda: remove(path))


def sign(recording_id) -> str:
    return signing.dumps({"r": str(recording_id)}, salt=SIGNING_SALT)


def unsign(token: str):
    """The recording id the token was issued for, or ``None`` (bad/expired)."""
    try:
        data = signing.loads(token, salt=SIGNING_SALT, max_age=settings.RECORDING_URL_TTL_SECONDS)
    except signing.BadSignature:  # includes SignatureExpired
        return None
    return data.get("r") if isinstance(data, dict) else None
