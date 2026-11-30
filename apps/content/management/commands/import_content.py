"""Import a content pack + its exercises from a JSON file.

Content updates never require a schema migration — see docs/contract/backend-map.md
"Column rules that are not obvious". Expected file shape:

{
  "version": "1.0.0",
  "checksum": "...",
  "exercises": [
    {
      "slug": "greeting-1",
      "module_code": "greetings",
      "level": 1,
      "diagnoses": ["apraxia"],
      "age_months": {"min": 36, "max": 60},
      ... any other content fields the app renders ...
    }
  ]
}
"""

import json

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.content.models import ContentPack, Exercise


class Command(BaseCommand):
    help = "Import a content pack and its exercises from a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--channel", default="stable")
        parser.add_argument("--set-current", action="store_true")

    def handle(self, path, channel, set_current, **options):
        with open(path) as f:
            data = json.load(f)

        version = data["version"]
        checksum = data.get("checksum", "")
        exercises = data["exercises"]

        with transaction.atomic():
            pack, _ = ContentPack.objects.update_or_create(
                version=version,
                channel=channel,
                defaults={"checksum": checksum, "is_current": set_current},
            )
            for doc in exercises:
                Exercise.objects.update_or_create(
                    slug=doc["slug"], defaults={"pack": pack, "document": doc}
                )

        self.stdout.write(
            self.style.SUCCESS(f"{len(exercises)} ta mashq import qilindi ({channel}:{version}).")
        )
