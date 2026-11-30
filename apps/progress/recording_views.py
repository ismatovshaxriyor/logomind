"""B9 — a child's voice recordings.

Access is the rule that guards everything else about the child, and nothing
looser: uploading needs ``Child.objects.writable_by``, listing needs
``readable_by``. The audio itself is fetched through a short-lived signed
link (the one place a request is authorised by signature instead of a
bearer token — a media player cannot send headers).
"""

import os
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.generics import ListCreateAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.children.models import Child
from apps.common.throttles import RecordingUploadThrottle

from . import recordings
from .models import Recording, Session
from .read_views import RANGE_PARAMS, ChildReadMixin


class PayloadTooLarge(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "Fayl juda katta."
    default_code = "payload_too_large"


class RecordingsDisabled(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Ovoz yozuvlari bu serverda yoqilmagan."
    default_code = "recordings_disabled"


class RecordingUploadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    file = serializers.FileField()
    exercise_slug = serializers.CharField(max_length=150)
    prompt_id = serializers.CharField(max_length=150)
    session_id = serializers.UUIDField(required=False, allow_null=True)
    recorded_at = serializers.DateTimeField()
    duration_ms = serializers.IntegerField(min_value=1)

    def validate_duration_ms(self, value):
        if value > settings.RECORDINGS_MAX_DURATION_MS:
            raise serializers.ValidationError("Yozuv juda uzun.")
        return value

    def validate_file(self, upload):
        if upload.size > settings.RECORDINGS_MAX_BYTES:
            raise serializers.ValidationError("Fayl juda katta.")
        head = upload.read(12)
        upload.seek(0)
        if not recordings.is_audio(head):
            raise serializers.ValidationError("Fayl m4a (MP4 audio) bo'lishi kerak.")
        return upload


class RecordingSerializer(serializers.ModelSerializer):
    child_id = serializers.UUIDField()
    session_id = serializers.UUIDField(allow_null=True)
    file_url = serializers.SerializerMethodField()
    file_url_expires_at = serializers.SerializerMethodField()

    class Meta:
        model = Recording
        fields = [
            "id",
            "child_id",
            "session_id",
            "exercise_slug",
            "prompt_id",
            "recorded_at",
            "duration_ms",
            "size_bytes",
            "file_url",
            "file_url_expires_at",
        ]

    def get_file_url(self, obj) -> str:
        path = reverse("recording-file", kwargs={"pk": obj.pk})
        return self.context["request"].build_absolute_uri(f"{path}?token={recordings.sign(obj.pk)}")

    def get_file_url_expires_at(self, obj) -> str:
        expires = timezone.now() + timedelta(seconds=settings.RECORDING_URL_TTL_SECONDS)
        return serializers.DateTimeField().to_representation(expires)


@extend_schema(
    tags=["Recordings"],
    parameters=[
        *RANGE_PARAMS,
        OpenApiParameter("exercise_slug", str, description="Faqat shu mashq."),
    ],
)
class RecordingListCreateView(ChildReadMixin, ListCreateAPIView):
    serializer_class = RecordingSerializer
    parser_classes = [MultiPartParser]

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.request.method == "POST":
            throttles.append(RecordingUploadThrottle())
        return throttles

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Refuse an oversized upload before the body is parsed (parsing spools
        # it to disk). The file's own size is checked again after parsing.
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if request.method == "POST" and length > settings.RECORDINGS_MAX_BYTES + 64 * 1024:
            raise PayloadTooLarge()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Recording.objects.none()
        child = self.get_child()
        start, end = self.get_range()
        qs = Recording.objects.filter(child=child)
        if start:
            qs = qs.filter(recorded_at__gte=start)
        if end:
            qs = qs.filter(recorded_at__lt=end)
        slug = self.request.query_params.get("exercise_slug")
        if slug:
            qs = qs.filter(exercise_slug=slug)
        return qs.order_by("-recorded_at", "id")

    @extend_schema(
        request={"multipart/form-data": RecordingUploadSerializer},
        responses={200: RecordingSerializer, 201: RecordingSerializer},
    )
    def post(self, request, child_id):
        if not settings.RECORDINGS_ENABLED:
            raise RecordingsDisabled()
        child = self.get_child()
        if not Child.objects.writable_by(request.user).filter(pk=child.pk).exists():
            raise PermissionDenied("Bu bolaga yozuv yuklashga ruxsat yo'q.")

        form = RecordingUploadSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data

        session_id = data.get("session_id")
        if session_id and not Session.objects.filter(pk=session_id, child=child).exists():
            raise ValidationError({"session_id": ["Bu sessiya ko'rsatilgan bolaga tegishli emas."]})

        existing = Recording.objects.filter(pk=data["id"]).first()
        if existing and existing.child_id != child.id:
            # Same id, other child: never overwrite someone else's recording.
            raise ValidationError({"id": ["Bu id boshqa yozuvga tegishli."]})
        if (
            existing is None
            and Recording.objects.filter(child=child).count() >= settings.RECORDINGS_MAX_PER_CHILD
        ):
            raise ValidationError({"detail": "Bu bola uchun yozuvlar soni chegarasiga yetdi."})

        upload = data["file"]
        recording = existing or Recording(id=data["id"], child=child)
        recording.session_id = session_id
        recording.exercise_slug = data["exercise_slug"]
        recording.prompt_id = data["prompt_id"]
        recording.recorded_at = data["recorded_at"]
        recording.duration_ms = data["duration_ms"]
        recording.size_bytes = upload.size

        recordings.write(recording, upload.chunks())
        try:
            with transaction.atomic():
                recording.save()
        except Exception:
            if existing is None:
                recordings.remove(recordings.path_for(recording))
            raise

        serializer = RecordingSerializer(recording, context={"request": request})
        return Response(serializer.data, status=200 if existing else 201)


@extend_schema(tags=["Recordings"], auth=[], responses={(200, "audio/mp4"): bytes})
class RecordingFileView(APIView):
    """Streams one recording for a valid signed link. No bearer token: the
    link *is* the credential, bound to this recording and expiring in
    ``RECORDING_URL_TTL_SECONDS``."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, pk):
        if recordings.unsign(request.query_params.get("token", "")) != str(pk):
            raise PermissionDenied("Havola yaroqsiz yoki muddati o'tgan.")
        recording = get_object_or_404(Recording, pk=pk)
        path = recordings.path_for(recording)
        try:
            handle = open(path, "rb")  # noqa: SIM115 - FileResponse closes it
        except FileNotFoundError:
            raise Http404 from None
        response = FileResponse(handle, content_type="audio/mp4")
        response["Content-Length"] = os.fstat(handle.fileno()).st_size
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
