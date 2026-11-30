from django.conf import settings
from rest_framework import serializers

from apps.children.models import Child

from .models import Assignment, SessionNote


class WritableChildField(serializers.PrimaryKeyRelatedField):
    """A child the caller may *write to*.

    Scoping the queryset (instead of checking afterwards) makes "no such
    child" and "no access to that child" the same ``400`` — the API never
    confirms that someone else's child id exists. Access is decided by
    ``Child.objects.writable_by`` and nowhere else.
    """

    default_error_messages = {
        "does_not_exist": "Bu bola topilmadi yoki unga yozishga ruxsat yo'q.",
    }

    def get_queryset(self):
        return Child.objects.writable_by(self.context["request"].user)


class AssignmentSerializer(serializers.ModelSerializer):
    child = WritableChildField()
    note = serializers.CharField(
        required=False, allow_blank=True, max_length=settings.SESSION_NOTE_MAX_LENGTH
    )

    class Meta:
        model = Assignment
        fields = [
            "id",
            "child",
            "exercise_slug",
            "assigned_by",
            "due_at",
            "note",
            "created_at",
            "completed_at",
        ]
        read_only_fields = ["id", "assigned_by", "created_at", "completed_at"]

    def create(self, validated_data):
        validated_data["assigned_by"] = self.context["request"].user
        return super().create(validated_data)


class SessionNoteSerializer(serializers.ModelSerializer):
    child = WritableChildField()
    # 1-4000 characters. The same bounds are a CHECK constraint in the
    # database; validating here turns a violation into a 400, not a 500.
    body = serializers.CharField(min_length=1, max_length=settings.SESSION_NOTE_MAX_LENGTH)

    class Meta:
        model = SessionNote
        fields = ["id", "child", "author", "session", "body", "created_at"]
        read_only_fields = ["id", "author", "created_at"]

    def validate(self, attrs):
        child = attrs.get("child") or getattr(self.instance, "child", None)
        if self.instance is not None and child.id != self.instance.child_id:
            raise serializers.ValidationError(
                {"child": "Eslatmani boshqa bolaga ko'chirib bo'lmaydi."}
            )
        session = attrs.get("session")
        if session and child and session.child_id != child.id:
            raise serializers.ValidationError(
                {"session": "Bu sessiya ko'rsatilgan bolaga tegishli emas."}
            )
        return attrs

    def create(self, validated_data):
        validated_data["author"] = self.context["request"].user
        return super().create(validated_data)
