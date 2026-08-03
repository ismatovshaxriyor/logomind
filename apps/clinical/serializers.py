from rest_framework import serializers

from apps.children.access import can_write_child

from .models import Assignment, SessionNote


class AssignmentSerializer(serializers.ModelSerializer):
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

    def validate_child(self, value):
        request = self.context["request"]
        if not can_write_child(request.user, value.id):
            raise serializers.ValidationError("Bu bolaga vazifa biriktirishga ruxsat yo'q.")
        return value

    def create(self, validated_data):
        validated_data["assigned_by"] = self.context["request"].user
        return super().create(validated_data)


class SessionNoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = SessionNote
        fields = ["id", "child", "author", "session", "body", "created_at"]
        read_only_fields = ["id", "author", "created_at"]

    def validate_child(self, value):
        request = self.context["request"]
        if not can_write_child(request.user, value.id):
            raise serializers.ValidationError("Bu bolaga eslatma yozishga ruxsat yo'q.")
        return value

    def validate(self, attrs):
        session = attrs.get("session")
        child = attrs.get("child") or getattr(self.instance, "child", None)
        if session and child and session.child_id != child.id:
            raise serializers.ValidationError(
                {"session": "Bu sessiya ko'rsatilgan bolaga tegishli emas."}
            )
        return attrs

    def create(self, validated_data):
        validated_data["author"] = self.context["request"].user
        return super().create(validated_data)
