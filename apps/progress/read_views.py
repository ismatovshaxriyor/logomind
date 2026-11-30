"""B1 — the therapist's (and the parent's) read path for a child's progress.

The write path (``/sync/*``) stays write-only for the device; these are
separate, read-only endpoints. Access is exactly ``Child.objects.readable_by``
— a stranger gets the same 404 as for a child that does not exist.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.children.models import Child

from .models import Assessment, Reward, Session
from .summary import previous_period, summarise


class DateRangeSerializer(serializers.Serializer):
    """``?from=&to=`` — ISO dates, both inclusive, read in ``LOCAL_TIME_ZONE``."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["from"] = serializers.DateField(required=False)
        self.fields["to"] = serializers.DateField(required=False)

    def validate(self, attrs):
        if "from" in attrs and "to" in attrs and attrs["from"] > attrs["to"]:
            raise serializers.ValidationError({"from": "'from' 'to' dan katta bo'lmasligi kerak."})
        return attrs

    def bounds(self):
        """``(start, end)`` as aware datetimes, ``end`` exclusive; either may be None."""
        tz = ZoneInfo(settings.LOCAL_TIME_ZONE)
        data = self.validated_data
        start = (
            timezone.make_aware(datetime.combine(data["from"], time.min), tz)
            if "from" in data
            else None
        )
        end = (
            timezone.make_aware(datetime.combine(data["to"] + timedelta(days=1), time.min), tz)
            if "to" in data
            else None
        )
        return start, end


RANGE_PARAMS = [
    OpenApiParameter(
        "from", str, description="ISO sana (YYYY-MM-DD), shu kunni ham o'z ichiga oladi."
    ),
    OpenApiParameter(
        "to", str, description="ISO sana (YYYY-MM-DD), shu kunni ham o'z ichiga oladi."
    ),
]


class AnswerReadSerializer(serializers.Serializer):
    round_index = serializers.IntegerField()
    is_correct = serializers.BooleanField()
    answered_at = serializers.DateTimeField()
    response = serializers.JSONField()


class SessionReadSerializer(serializers.ModelSerializer):
    child_id = serializers.UUIDField()
    answers = AnswerReadSerializer(many=True)

    class Meta:
        model = Session
        fields = ["id", "child_id", "exercise_slug", "started_at", "finished_at", "answers"]


class RewardReadSerializer(serializers.ModelSerializer):
    child_id = serializers.UUIDField()
    session_id = serializers.UUIDField(allow_null=True)

    class Meta:
        model = Reward
        fields = ["id", "child_id", "session_id", "kind", "awarded_at"]


class AssessmentReadSerializer(serializers.ModelSerializer):
    child_id = serializers.UUIDField()
    starting_level = serializers.CharField(source="intake_band")

    class Meta:
        model = Assessment
        fields = ["id", "child_id", "starting_level", "assessed_at"]


class ChildReadMixin:
    def get_child(self):
        return get_object_or_404(
            Child.objects.readable_by(self.request.user), pk=self.kwargs["child_id"]
        )

    def get_range(self):
        params = DateRangeSerializer(
            data={k: v for k, v in self.request.query_params.items() if k in ("from", "to")}
        )
        params.is_valid(raise_exception=True)
        return params.bounds()


@extend_schema(
    tags=["Progress read"],
    parameters=[
        *RANGE_PARAMS,
        OpenApiParameter("exercise_slug", str, description="Faqat shu mashq."),
    ],
)
class ChildSessionsView(ChildReadMixin, ListAPIView):
    serializer_class = SessionReadSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Session.objects.none()
        child = self.get_child()
        start, end = self.get_range()
        qs = Session.objects.filter(child=child).prefetch_related("answers")
        if start:
            qs = qs.filter(started_at__gte=start)
        if end:
            qs = qs.filter(started_at__lt=end)
        slug = self.request.query_params.get("exercise_slug")
        if slug:
            qs = qs.filter(exercise_slug=slug)
        return qs.order_by("-started_at", "id")


@extend_schema(tags=["Progress read"], parameters=RANGE_PARAMS)
class ChildRewardsView(ChildReadMixin, ListAPIView):
    serializer_class = RewardReadSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Reward.objects.none()
        child = self.get_child()
        start, end = self.get_range()
        qs = Reward.objects.filter(child=child)
        if start:
            qs = qs.filter(awarded_at__gte=start)
        if end:
            qs = qs.filter(awarded_at__lt=end)
        return qs.order_by("-awarded_at", "id")


@extend_schema(tags=["Progress read"], parameters=RANGE_PARAMS)
class ChildAssessmentsView(ChildReadMixin, ListAPIView):
    serializer_class = AssessmentReadSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Assessment.objects.none()
        child = self.get_child()
        start, end = self.get_range()
        qs = Assessment.objects.filter(child=child)
        if start:
            qs = qs.filter(assessed_at__gte=start)
        if end:
            qs = qs.filter(assessed_at__lt=end)
        return qs.order_by("-assessed_at", "id")


@extend_schema(tags=["Progress read"], parameters=RANGE_PARAMS, responses=dict)
class ChildSummaryView(ChildReadMixin, APIView):
    def get(self, request, child_id):
        child = self.get_child()
        start, end = self.get_range()
        both = start is not None and end is not None
        prior = (child, *previous_period(start, end)) if both else None
        return Response(summarise(child, start, end, with_trend=both, prior=prior))
