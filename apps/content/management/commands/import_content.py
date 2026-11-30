"""Import a content pack + its exercises from a JSON file.

    python manage.py import_content path/to/pack.json --channel stable --set-current

Content updates never require a schema migration — see
docs/contract/backend-map.md "Column rules that are not obvious". Expected
file shape:

{
  "version": "1.0.0",
  "checksum": "...",            # optional
  "exercises": [
    {
      "slug": "greeting-1",
      "module_code": "greetings",
      "level": 1,                # 1-4
      "diagnoses": ["apraxia"],
      "age_months": {"min": 36, "max": 60},
      ... any other content fields the app renders ...
    }
  ]
}

All or nothing: the file is validated first, and nothing is written if any
exercise is invalid. Re-running with the same file is a no-op. A pack that is
already current stays current unless another one is promoted with
``--set-current``.
"""

import json

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.content.models import Channel, ContentPack, Exercise
from apps.content.validators import validate_document


class Command(BaseCommand):
    help = "Import a content pack and its exercises from a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--channel", default=Channel.STABLE, choices=Channel.values)
        parser.add_argument("--set-current", action="store_true")

    def handle(self, path, channel, set_current, **options):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except OSError as exc:
            raise CommandError(f"Faylni o'qib bo'lmadi: {exc.strerror}") from exc
        except json.JSONDecodeError as exc:
            raise CommandError(f"JSON noto'g'ri: {exc}") from exc

        version, exercises = self._validate(data)

        defaults = {"checksum": data.get("checksum", "")}
        if set_current:
            defaults["is_current"] = True  # never *demote* a pack by re-importing it

        with transaction.atomic():
            pack, created = ContentPack.objects.update_or_create(
                version=version, channel=channel, defaults=defaults
            )
            for doc in exercises:
                Exercise.objects.update_or_create(
                    slug=doc["slug"], defaults={"pack": pack, "document": doc}
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"{len(exercises)} ta mashq import qilindi ({channel}:{version}"
                f"{', joriy' if pack.is_current else ''})."
            )
        )

    @staticmethod
    def _validate(data):
        if not isinstance(data, dict):
            raise CommandError("Fayl JSON obyekt bo'lishi kerak.")
        version = data.get("version")
        if not isinstance(version, str) or not version or len(version) > 32:
            raise CommandError("'version' (32 belgigacha matn) majburiy.")
        checksum = data.get("checksum", "")
        if not isinstance(checksum, str) or len(checksum) > 64:
            raise CommandError("'checksum' 64 belgigacha matn bo'lishi kerak.")
        exercises = data.get("exercises")
        if not isinstance(exercises, list) or not exercises:
            raise CommandError("'exercises' bo'sh bo'lmagan ro'yxat bo'lishi kerak.")

        problems, seen = [], set()
        for index, doc in enumerate(exercises):
            slug = doc.get("slug") if isinstance(doc, dict) else None
            label = slug or f"#{index}"
            if not isinstance(slug, str) or not slug or len(slug) > 150:
                problems.append(f"{label}: 'slug' (150 belgigacha matn) majburiy.")
                continue
            if slug in seen:
                problems.append(f"{slug}: slug takrorlangan.")
            seen.add(slug)
            try:
                validate_document(doc)
            except ValidationError as exc:
                problems.extend(f"{slug}: {message}" for message in exc.messages)
        if problems:
            raise CommandError(
                "Import to'xtatildi, hech narsa yozilmadi:\n  " + "\n  ".join(problems)
            )
        return version, exercises
