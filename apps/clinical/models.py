"""assignments, session_notes — see docs/contract/backend-map.md "What is not built
#3" and "#4"."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Length

from apps.children.models import Child
from apps.progress.models import Session

# Registers `__length` as a queryset/constraint lookup on TextField — needed
# below to express `char_length(body) between 1 and 4000` as a CheckConstraint.
models.TextField.register_lookup(Length)


class Assignment(models.Model):
    """Therapist assigns an exercise slug to a child. The parent's home
    screen shows it above the daily plan until `completed_at` is set."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="assignments")
    exercise_slug = models.CharField(max_length=150)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assignments_made"
    )
    due_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["assigned_by", "-created_at"], name="assignments_author_idx"),
            models.Index(
                fields=["child", "completed_at", "created_at"], name="assignments_child_idx"
            ),
        ]
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.child_id}:{self.exercise_slug}"


class SessionNote(models.Model):
    """`session` is nullable and ON DELETE SET NULL — a note about a child's
    week is not about one session, and deleting a session must not erase a
    clinician's observation. Matches the spec's SQL verbatim; see
    docs/contract/backend-map.md "What is not built #4"."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="authored_notes"
    )
    session = models.ForeignKey(
        Session, on_delete=models.SET_NULL, null=True, blank=True, related_name="notes"
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["child", "-created_at"], name="session_notes_child_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(body__length__gte=1) & Q(body__length__lte=4000),
                name="session_notes_body_length",
            )
        ]
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.child_id}@{self.created_at:%Y-%m-%d}"
