from rest_framework import serializers

from .models import ContentPack, Exercise


class ContentPackSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContentPack
        fields = ["id", "version", "channel", "checksum", "published_at", "is_current"]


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
