"""Record a pack's downloadable media archives (B2).

    # 1. put the zips where Caddy serves them (scp/rsync, outside Django):
    #      packs/<channel>/<version>/media.zip       images + language-neutral assets
    #      packs/<channel>/<version>/audio-uz.zip    voice-over per language
    #      packs/<channel>/<version>/audio-ru.zip
    #      packs/<channel>/<version>/audio-en.zip
    # 2. record them:
    python manage.py publish_media 5 [--channel stable]

Whatever of those files exists is measured (size, sha256) and written to
``ContentPack.archives``; the client verifies both after download. Files that
are absent are left alone — publish the images first and the audio later if
you like. Re-running after replacing a file refreshes size and hash.

Nothing is uploaded or served by Django, and nothing leaves this server.
"""

import hashlib
import re
import zipfile
from pathlib import PurePosixPath

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.content.models import Channel, ContentPack

FILES = {
    "media": "media.zip",
    "audio_uz": "audio-uz.zip",
    "audio_ru": "audio-ru.zip",
    "audio_en": "audio-en.zip",
}
SAFE_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _check_zip(path):
    """A broken or hostile archive must never be offered to a phone."""
    if not zipfile.is_zipfile(path):
        raise CommandError(f"{path.name}: zip arxiv emas.")
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad:
            raise CommandError(f"{path.name}: buzilgan yozuv: {bad}")
        for name in zf.namelist():
            parts = PurePosixPath(name).parts
            if name.startswith(("/", "\\")) or ".." in parts or "\\" in name:
                raise CommandError(f"{path.name}: xavfli yo'l arxivda: {name!r}")


class Command(BaseCommand):
    help = "Record size/hash/URL of a pack's media archives from PACKS_DIR."

    def add_arguments(self, parser):
        parser.add_argument("version")
        parser.add_argument("--channel", default=Channel.STABLE, choices=Channel.values)

    def handle(self, version, channel, **options):
        if not SAFE_VERSION.match(version):
            raise CommandError("version faqat harf, raqam, '.', '_' va '-' dan iborat bo'lsin.")
        if not settings.PACKS_BASE_URL:
            raise CommandError(
                "PACKS_BASE_URL o'rnatilmagan (masalan https://api.example.uz/packs)."
            )
        try:
            pack = ContentPack.objects.get(version=version, channel=channel)
        except ContentPack.DoesNotExist:
            raise CommandError(
                f"{channel}:{version} paketi yo'q — avval import_content bilan yarating."
            ) from None

        folder = settings.PACKS_DIR / channel / version
        found = {
            name: folder / filename
            for name, filename in FILES.items()
            if (folder / filename).is_file()
        }
        if not found:
            raise CommandError(f"{folder} ichida arxiv topilmadi ({', '.join(FILES.values())}).")

        archives = dict(pack.archives or {})
        for name, path in found.items():
            _check_zip(path)
            archives[name] = {
                "url": f"{settings.PACKS_BASE_URL}/{channel}/{version}/{path.name}",
                "size_bytes": path.stat().st_size,
                "checksum": _sha256(path),
            }

        with transaction.atomic():
            pack.archives = archives
            if "media" in archives:
                pack.checksum = archives["media"]["checksum"]
            pack.full_clean()
            pack.save()

        for name in found:
            self.stdout.write(
                f"  {name}: {archives[name]['size_bytes']} bayt, {archives[name]['checksum']}"
            )
        self.stdout.write(
            self.style.SUCCESS(f"{channel}:{version} — {len(found)} ta arxiv yozildi.")
        )
