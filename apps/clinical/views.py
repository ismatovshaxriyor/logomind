"""assignments, session_notes — see docs/contract/backend-map.md "What is not built
#3" and "#4"."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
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


@extend_schema(tags=["Clinical"])
class AssignmentListCreateView(ListCreateAPIView):
    serializer_class = AssignmentSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsTherapistRole()]
        return [IsAuthenticated()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Assignment.objects.none()
        qs = Assignment.objects.filter(child__in=Child.objects.readable_by(self.request.user))
        child_id = self.request.query_params.get("child")
        if child_id:
            qs = qs.filter(child_id=child_id)
        if self.request.query_params.get("outstanding") == "true":
            qs = qs.filter(completed_at__isnull=True)
        return qs


@extend_schema(tags=["Clinical"], request=None, responses=AssignmentSerializer)
class AssignmentCompleteView(APIView):
    """Idempotent: the first completion time is the one that sticks."""

    def post(self, request, pk):
        assignment = get_object_or_404(
            Assignment.objects.filter(child__in=Child.objects.writable_by(request.user)), pk=pk
        )
        if assignment.completed_at is None:
            assignment.completed_at = timezone.now()
            assignment.save(update_fields=["completed_at"])
        return Response(AssignmentSerializer(assignment).data)


@extend_schema(tags=["Clinical"])
class SessionNoteListCreateView(ListCreateAPIView):
    serializer_class = SessionNoteSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SessionNote.objects.none()
        qs = SessionNote.objects.filter(child__in=Child.objects.readable_by(self.request.user))
        child_id = self.request.query_params.get("child")
        if child_id:
            qs = qs.filter(child_id=child_id)
        return qs


@extend_schema(tags=["Clinical"])
class SessionNoteDetailView(RetrieveUpdateDestroyAPIView):
    serializer_class = SessionNoteSerializer

    def get_queryset(self):
        return SessionNote.objects.filter(child__in=Child.objects.readable_by(self.request.user))

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method not in SAFE_METHODS and not can_write_child(request.user, obj.child_id):
            self.permission_denied(request, message="Bu eslatmani tahrirlashga ruxsat yo'q.")
