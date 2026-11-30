from rest_framework import serializers

from apps.children.access import can_write_child
from apps.common.sync import PushSerializer

from .models import Answer, Assessment, IntakeBand, Reward, Session


class SessionPushSerializer(PushSerializer):
    child_id = serializers.UUIDField()
    exercise_slug = serializers.CharField(max_length=150)
    started_at = serializers.DateTimeField()
    finished_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate(self, attrs):
        request = self.context["request"]
        if not can_write_child(request.user, attrs["child_id"]):
            raise serializers.ValidationError("Bu bolani tahrirlashga ruxsat yo'q.")
        return attrs

    def build_instance(self, validated_data):
        return Session(
            id=validated_data["id"],
            child_id=validated_data["child_id"],
            exercise_slug=validated_data["exercise_slug"],
            started_at=validated_data["started_at"],
            finished_at=validated_data.get("finished_at"),
        )


class AnswerPushSerializer(PushSerializer):
    """`session_id` is injected server-side from the parent session row this
    answer was nested under — see apps.progress.views.SessionsPushView."""

    session_id = serializers.UUIDField()
    round_index = serializers.IntegerField(min_value=0)
    is_correct = serializers.BooleanField()
    response = serializers.JSONField(required=False, default=dict)
    answered_at = serializers.DateTimeField()

    def validate(self, attrs):
        request = self.context["request"]
        session = Session.objects.filter(pk=attrs["session_id"]).only("id", "child_id").first()
        if session is None:
            raise serializers.ValidationError({"session_id": "Sessiya topilmadi."})
        if not can_write_child(request.user, session.child_id):
            raise serializers.ValidationError("Bu bolani tahrirlashga ruxsat yo'q.")
        return attrs

    def build_instance(self, validated_data):
        return Answer(
            id=validated_data["id"],
            session_id=validated_data["session_id"],
            round_index=validated_data["round_index"],
            is_correct=validated_data["is_correct"],
            response=validated_data.get("response", {}),
            answered_at=validated_data["answered_at"],
        )


class RewardPushSerializer(PushSerializer):
    child_id = serializers.UUIDField()
    session_id = serializers.UUIDField(required=False, allow_null=True)
    kind = serializers.CharField(max_length=50)
    awarded_at = serializers.DateTimeField()

    def validate(self, attrs):
        request = self.context["request"]
        if not can_write_child(request.user, attrs["child_id"]):
            raise serializers.ValidationError("Bu bolani tahrirlashga ruxsat yo'q.")
        session_id = attrs.get("session_id")
        if (
            session_id
            and not Session.objects.filter(pk=session_id, child_id=attrs["child_id"]).exists()
        ):
            raise serializers.ValidationError(
                {"session_id": "Bu sessiya ko'rsatilgan bolaga tegishli emas."}
            )
        return attrs

    def build_instance(self, validated_data):
        return Reward(
            id=validated_data["id"],
            child_id=validated_data["child_id"],
            session_id=validated_data.get("session_id"),
            kind=validated_data["kind"],
            awarded_at=validated_data["awarded_at"],
        )


class AssessmentPushSerializer(PushSerializer):
    """Wire field is `starting_level` (matches the original Postgres column
    name), mapped onto the model's `intake_band` attribute — see "defect 1"
    in docs/contract/backend-map.md. A tier-like value ("3") is rejected here; only
    foundation/intermediate/advanced pass."""

    child_id = serializers.UUIDField()
    starting_level = serializers.ChoiceField(choices=IntakeBand.choices, source="intake_band")
    assessed_at = serializers.DateTimeField()

    def validate(self, attrs):
        request = self.context["request"]
        if not can_write_child(request.user, attrs["child_id"]):
            raise serializers.ValidationError("Bu bolani tahrirlashga ruxsat yo'q.")
        return attrs

    def build_instance(self, validated_data):
        return Assessment(
            id=validated_data["id"],
            child_id=validated_data["child_id"],
            intake_band=validated_data["intake_band"],
            assessed_at=validated_data["assessed_at"],
            assessed_by=self.context["request"].user,
        )
