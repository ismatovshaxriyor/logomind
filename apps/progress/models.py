"""sessions, answers, rewards, assessments — device -> server, write-only.

See docs/contract/backend-map.md "The rule everything follows": there is no read
endpoint here, and there never should be — the device is the source of
truth for its own progress, this table is a backup + the channel a
therapist reads through (apps.clinical exposes the therapist-facing views).
"""

from django.conf import settings
from django.db import models

from apps.children.models import Child
from apps.common.models import TimeStampedModel, UUIDModel


class Session(UUIDModel, TimeStampedModel):
    """`finished_at` is nullable and never backfilled — an unfinished session
    means the child disengaged, which is clinical signal, not dirty data."""

    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="sessions")
    exercise_slug = models.CharField(max_length=150)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        indexes = [models.Index(fields=["child", "-started_at"])]

    def __str__(self):
        return f"{self.child_id}:{self.exercise_slug}@{self.started_at:%Y-%m-%d}"


class Answer(UUIDModel):
    """Keyed `(session, round_index)` — that is what makes a retried push
    idempotent. The conflict target for upsert is this pair, NOT `id`; see
    apps.common.sync and apps.progress.views."""

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="answers")
    round_index = models.PositiveIntegerField()
    is_correct = models.BooleanField()
    response = models.JSONField(default=dict, blank=True)
    answered_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "round_index"], name="unique_session_round")
        ]
        ordering = ("session", "round_index")

    def __str__(self):
        return f"{self.session_id}#{self.round_index}"


class Reward(UUIDModel):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="rewards")
    session = models.ForeignKey(
        Session, on_delete=models.SET_NULL, null=True, blank=True, related_name="rewards"
    )
    kind = models.CharField(max_length=50)
    awarded_at = models.DateTimeField()

    class Meta:
        ordering = ("-awarded_at",)

    def __str__(self):
        return f"{self.child_id}:{self.kind}"


class IntakeBand(models.TextChoices):
    """Distinct from Child.starting_level (a 1-4 difficulty tier). See
    "defect 1" in docs/contract/backend-map.md."""

    FOUNDATION = "foundation", "Boshlang'ich"
    INTERMEDIATE = "intermediate", "O'rta"
    ADVANCED = "advanced", "Yuqori"


class Assessment(UUIDModel):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="assessments")
    # db_column stays "starting_level" to match the original spec's wire
    # shape; the Python type is the enum, never the smallint on Child.
    intake_band = models.CharField(
        max_length=12, choices=IntakeBand.choices, db_column="starting_level"
    )
    assessed_at = models.DateTimeField()
    assessed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        ordering = ("-assessed_at",)

    def __str__(self):
        return f"{self.child_id}:{self.intake_band}"


class Recording(UUIDModel):
    """B9 — one recording of a child saying a word.

    The audio is a file on the server's private disk (see
    :mod:`apps.progress.recordings`); this row is its metadata. ``id`` is
    client-generated so a retried upload updates instead of duplicating.
    Deleting the row (directly, or through the child/account cascade) removes
    the file.
    """

    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="recordings")
    # A recording about a session survives the session being deleted.
    session = models.ForeignKey(
        Session, on_delete=models.SET_NULL, null=True, blank=True, related_name="recordings"
    )
    exercise_slug = models.CharField(max_length=150)
    prompt_id = models.CharField(max_length=150)
    recorded_at = models.DateTimeField()
    duration_ms = models.PositiveIntegerField()
    size_bytes = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-recorded_at",)
        indexes = [models.Index(fields=["child", "-recorded_at"])]

    def __str__(self):
        return f"{self.child_id}:{self.id}"
