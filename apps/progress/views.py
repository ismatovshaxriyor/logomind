"""sync/sessions, sync/rewards, sync/assessments — device -> server only.
See docs/contract/backend-map.md "The rule everything follows"."""

from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.sync import SyncPushView, process_push_rows

from .models import Answer, Assessment, Reward, Session
from .serializers import (
    AnswerPushSerializer,
    AssessmentPushSerializer,
    RewardPushSerializer,
    SessionPushSerializer,
)


@extend_schema(tags=["Progress sync"], request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class SessionsPushView(APIView):
    """_pushSessions — each session row carries its own nested `answers`
    array, exactly like the device sends it."""

    def post(self, request):
        payload = request.data
        if not isinstance(payload, dict) or not isinstance(payload.get("sessions"), list):
            return Response(
                {"detail": "Tana {'sessions': [...]} shaklida bo'lishi kerak."}, status=400
            )

        session_rows = []
        answer_rows = []
        for row in payload["sessions"]:
            if not isinstance(row, dict):
                session_rows.append(row)  # let the serializer reject it uniformly
                continue
            session_id = row.get("id")
            nested_answers = row.get("answers", [])
            if isinstance(nested_answers, list):
                for a in nested_answers:
                    answer_rows.append(
                        {**a, "session_id": session_id} if isinstance(a, dict) else a
                    )
            session_rows.append({k: v for k, v in row.items() if k != "answers"})

        with transaction.atomic():
            sessions_result = process_push_rows(
                serializer_class=SessionPushSerializer,
                model=Session,
                rows=session_rows,
                request=request,
                unique_fields=["id"],
                update_fields=["exercise_slug", "started_at", "finished_at", "updated_at"],
            )
            answers_result = process_push_rows(
                serializer_class=AnswerPushSerializer,
                model=Answer,
                rows=answer_rows,
                request=request,
                unique_fields=["session", "round_index"],
                update_fields=["is_correct", "response", "answered_at"],
            )

        return Response({"sessions": sessions_result, "answers": answers_result})


@extend_schema(
    tags=["Progress sync"], request=RewardPushSerializer(many=True), responses=OpenApiTypes.OBJECT
)
class RewardsPushView(SyncPushView):
    row_serializer_class = RewardPushSerializer
    model = Reward
    unique_fields = ["id"]
    update_fields = ["session", "kind", "awarded_at"]


@extend_schema(
    tags=["Progress sync"],
    request=AssessmentPushSerializer(many=True),
    responses=OpenApiTypes.OBJECT,
)
class AssessmentsPushView(SyncPushView):
    row_serializer_class = AssessmentPushSerializer
    model = Assessment
    unique_fields = ["id"]
    update_fields = ["intake_band", "assessed_at", "assessed_by"]
