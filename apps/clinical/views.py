"""assignments, session_notes — see docs/contract/backend-map.md "What is not
built #3" and "#4"."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.children.access import can_write_child
from apps.children.models import Child

from .models import Assignment, SessionNote
from .serializers import AssignmentSerializer, SessionNoteSerializer


class IsTherapistRole(BasePermission):
    """A parent never assigns — only a logoped/center does. Mirrors "a
    therapist must never discover children by browsing": the direction of
    initiative here is therapist -> child, the reverse of invites."""

    message = "Faqat logoped yoki markaz vazifa biriktira oladi."

    def has_permission(self, request, view):
        return request.user.role in (Role.LOGOPED, Role.CENTER)


class ChildFilterSerializer(serializers.Serializer):
    child = serializers.UUIDField(required=False)
    outstanding = serializers.BooleanField(required=False)


CHILD_PARAM = OpenApiParameter("child", str, description="Faqat shu bola (uuid).")


@extend_schema(
    tags=["Clinical"],
    parameters=[
        CHILD_PARAM,
        OpenApiParameter("outstanding", bool, description="`true` -> faqat bajarilmaganlar."),
    ],
)
class AssignmentListCreateView(ListCreateAPIView):
    serializer_class = AssignmentSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsTherapistRole()]
        return [IsAuthenticated()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Assignment.objects.none()
        filters = ChildFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        qs = Assignment.objects.filter(child__in=Child.objects.readable_by(self.request.user))
        if "child" in filters.validated_data:
            qs = qs.filter(child_id=filters.validated_data["child"])
        if filters.validated_data.get("outstanding"):
            qs = qs.filter(completed_at__isnull=True)
        return qs


@extend_schema(tags=["Clinical"], request=None, responses=AssignmentSerializer)
class AssignmentCompleteView(APIView):
    """Idempotent: the first completion time is the one that sticks, even
    when two requests race (the UPDATE only touches an uncompleted row)."""

    def post(self, request, pk):
        assignment = get_object_or_404(
            Assignment.objects.filter(child__in=Child.objects.writable_by(request.user)), pk=pk
        )
        Assignment.objects.filter(pk=assignment.pk, completed_at__isnull=True).update(
            completed_at=timezone.now()
        )
        assignment.refresh_from_db()
        return Response(AssignmentSerializer(assignment, context={"request": request}).data)


@extend_schema(tags=["Clinical"], parameters=[CHILD_PARAM])
class SessionNoteListCreateView(ListCreateAPIView):
    serializer_class = SessionNoteSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SessionNote.objects.none()
        filters = ChildFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        qs = SessionNote.objects.filter(child__in=Child.objects.readable_by(self.request.user))
        if "child" in filters.validated_data:
            qs = qs.filter(child_id=filters.validated_data["child"])
        return qs


@extend_schema(tags=["Clinical"])
class SessionNoteDetailView(RetrieveUpdateDestroyAPIView):
    serializer_class = SessionNoteSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SessionNote.objects.none()
        return SessionNote.objects.filter(child__in=Child.objects.readable_by(self.request.user))

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method not in SAFE_METHODS and not can_write_child(request.user, obj.child_id):
            self.permission_denied(request, message="Bu eslatmani tahrirlashga ruxsat yo'q.")
