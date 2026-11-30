from rest_framework import serializers

from apps.common.sync import PushSerializer, uuids_in

from .models import Answer, Assessment, IntakeBand, Reward, Session


def _load_sessions(rows, key, context) -> None:
    """Preload ``{session id: child id}`` for the sessions ``rows`` refer to."""
    ids = uuids_in(rows, key)
    sessions = Session.objects.filter(pk__in=ids).values_list("pk", "child_id") if ids else []
    context["_sessions"] = dict(sessions)


class SessionPushSerializer(PushSerializer):
    scope_fields = ("child_id",)

    child_id = serializers.UUIDField()
    exercise_slug = serializers.CharField(max_length=150)
    started_at = serializers.DateTimeField()
    finished_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate(self, attrs):
        self.require_write(attrs["child_id"])
        self.reject_foreign_id(attrs["id"], attrs["child_id"])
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
    answer was nested under — see apps.progress.views.SessionsPushView.

    The idempotency key is ``(session, round_index)``, not ``id``: a retry
    that carries a fresh client id for the same pair updates the existing
    row. The reverse is rejected — an id that is already used for a
    *different* pair would otherwise blow up on the primary key.
    """

    scope_fields = ("session_id", "round_index")

    session_id = serializers.UUIDField()
    round_index = serializers.IntegerField(min_value=0)
    is_correct = serializers.BooleanField()
    response = serializers.JSONField(required=False, default=dict)
    answered_at = serializers.DateTimeField()

    @classmethod
    def prepare_batch(cls, rows, context):
        _load_sessions(rows, "session_id", context)

    def validate(self, attrs):
        child_id = self.context["_sessions"].get(attrs["session_id"])
        if child_id is None:
            raise serializers.ValidationError({"session_id": "Sessiya topilmadi."})
        self.require_write(child_id)
        self.reject_foreign_id(attrs["id"], attrs["session_id"], attrs["round_index"])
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
    scope_fields = ("child_id",)

    child_id = serializers.UUIDField()
    session_id = serializers.UUIDField(required=False, allow_null=True)
    kind = serializers.CharField(max_length=50)
    awarded_at = serializers.DateTimeField()

    @classmethod
    def prepare_batch(cls, rows, context):
        _load_sessions(rows, "session_id", context)

    def validate(self, attrs):
        self.require_write(attrs["child_id"])
        self.reject_foreign_id(attrs["id"], attrs["child_id"])
        session_id = attrs.get("session_id")
        if session_id and self.context["_sessions"].get(session_id) != attrs["child_id"]:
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
    foundation/intermediate/advanced pass. Nothing is coerced."""

    scope_fields = ("child_id",)

    child_id = serializers.UUIDField()
    starting_level = serializers.ChoiceField(choices=IntakeBand.choices, source="intake_band")
    assessed_at = serializers.DateTimeField()

    def validate(self, attrs):
        self.require_write(attrs["child_id"])
        self.reject_foreign_id(attrs["id"], attrs["child_id"])
        return attrs

    def build_instance(self, validated_data):
        return Assessment(
            id=validated_data["id"],
            child_id=validated_data["child_id"],
            intake_band=validated_data["intake_band"],
            assessed_at=validated_data["assessed_at"],
            assessed_by=self.context["request"].user,
        )
