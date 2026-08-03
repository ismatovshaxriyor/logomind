"""Read-only for the app — content flows server -> device, never the other
way, and never through the progress path."""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView, RetrieveAPIView

from .models import Channel, ContentPack, Exercise
from .serializers import ContentPackSerializer, ExerciseSerializer


@extend_schema(tags=["Content"])
class CurrentContentPackView(RetrieveAPIView):
    serializer_class = ContentPackSerializer

    def get_object(self):
        channel = self.request.query_params.get("channel", Channel.STABLE)
        pack = ContentPack.objects.filter(channel=channel, is_current=True).first()
        if pack is None:
            raise NotFound("Joriy kontent paketi topilmadi.")
        return pack


@extend_schema(tags=["Content"])
class ExerciseListView(ListAPIView):
    serializer_class = ExerciseSerializer

    def get_queryset(self):
        qs = Exercise.objects.all().order_by("module_code", "level", "slug")
        pack_id = self.request.query_params.get("pack")
        if pack_id:
            qs = qs.filter(pack_id=pack_id)
        since = self.request.query_params.get("since")
        if since:
            qs = qs.filter(updated_at__gte=since)
        return qs
