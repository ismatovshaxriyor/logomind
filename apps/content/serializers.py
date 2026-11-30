from rest_framework import serializers

from .models import ContentPack, Exercise

LANGUAGES = ("uz", "ru", "en")


class ContentPackSerializer(serializers.ModelSerializer):
    """B2 — the pack plus where to download its media.

    ``media_url``/``size_bytes``/``checksum`` describe the shared archive
    (images and everything language-neutral); ``download_url`` is the same URL
    under the name the first draft of the contract used. Audio is split per
    language so a family only pulls its own. Anything not published is
    ``null``.
    """

    class Meta:
        model = ContentPack
        fields = ["id", "version", "channel", "checksum", "published_at", "is_current"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        archives = instance.archives or {}
        media = archives.get("media") or {}
        data["checksum"] = media.get("checksum") or data["checksum"]
        data["media_url"] = media.get("url")
        data["download_url"] = media.get("url")
        data["size_bytes"] = media.get("size_bytes")
        for lang in LANGUAGES:
            audio = archives.get(f"audio_{lang}") or {}
            data[f"audio_url_{lang}"] = audio.get("url")
            data[f"audio_size_bytes_{lang}"] = audio.get("size_bytes")
            data[f"audio_checksum_{lang}"] = audio.get("checksum")
        return data


class ExerciseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Exercise
        fields = [
            "id",
            "pack",
            "slug",
            "document",
            "module_code",
            "level",
            "diagnoses",
            "age_min_months",
            "age_max_months",
            "updated_at",
        ]
