"""Read-only for the app — content flows server -> device, never the other
way, and never through the progress path.

B3: both endpoints are public (``AllowAny``). The catalogue is not personal
data, and the app fetches it before — or without — signing in. They also
ignore any ``Authorization`` header: an expired access token must not turn a
public read into a 401.
"""

from datetime import UTC

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny

from .models import Channel, ContentPack, Exercise
from .serializers import ContentPackSerializer, ExerciseSerializer


class PublicReadMixin:
    permission_classes = [AllowAny]
    authentication_classes = []


@extend_schema(
    tags=["Content"],
    auth=[],
    parameters=[
        OpenApiParameter(
            "channel", str, description="`stable` (default) yoki `beta`.", enum=["stable", "beta"]
        )
    ],
)
class CurrentContentPackView(PublicReadMixin, RetrieveAPIView):
    serializer_class = ContentPackSerializer

    def get_object(self):
        channel = self.request.query_params.get("channel", Channel.STABLE)
        pack = ContentPack.objects.filter(channel=channel, is_current=True).first()
        if pack is None:
            raise NotFound("Joriy kontent paketi topilmadi.")
        return pack


class ExerciseQuerySerializer(serializers.Serializer):
    pack = serializers.UUIDField(required=False)
    # A `since` without a zone is taken as UTC (the app sends `...Z`).
    since = serializers.DateTimeField(required=False, default_timezone=UTC)


@extend_schema(
    tags=["Content"],
    auth=[],
    parameters=[
        OpenApiParameter("pack", str, description="Faqat shu paketning mashqlari (uuid)."),
        OpenApiParameter(
            "since",
            str,
            description="ISO sana-vaqt. Faqat shundan KEYIN yangilangan mashqlar (inkremental sync).",
        ),
    ],
)
class ExerciseListView(PublicReadMixin, ListAPIView):
    serializer_class = ExerciseSerializer

    def get_queryset(self):
        params = ExerciseQuerySerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        qs = Exercise.objects.all().order_by("module_code", "level", "slug")
        if "pack" in params.validated_data:
            qs = qs.filter(pack_id=params.validated_data["pack"])
        if "since" in params.validated_data:
            qs = qs.filter(updated_at__gt=params.validated_data["since"])
        return qs
