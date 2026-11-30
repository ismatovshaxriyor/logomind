"""children, child_diagnoses, child_access — see docs/contract/backend-map.md
"Identity" and "What is not built #2"."""

import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.common.models import TimeStampedModel, UUIDModel


class ChildQuerySet(models.QuerySet):
    """The one place access to a child is decided. Nothing else may
    re-implement this — see docs/contract/backend-map.md "Identity"."""

    def readable_by(self, user):
        return self.filter(Q(owner=user) | Q(access_grants__grantee=user)).distinct()

    def writable_by(self, user):
        return self.filter(
            Q(owner=user) | Q(access_grants__grantee=user, access_grants__can_edit=True)
        ).distinct()

    def owned_by(self, user):
        return self.filter(owner=user)


class Child(UUIDModel, TimeStampedModel):
    """Never has its own account — a child never signs in. Deliberately has
    no avatar field: photographs of children stay on the device only (see
    docs/contract/backend-map.md "Column rules that are not obvious")."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="owned_children"
    )
    full_name = models.CharField(max_length=150)
    birth_date = models.DateField(null=True, blank=True)
    # Difficulty tier (1-4) — NOT the same thing as assessments.intake_band,
    # which is an enum. See "defect 1" in docs/contract/backend-map.md.
    starting_level = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(4)]
    )

    objects = ChildQuerySet.as_manager()

    class Meta(TimeStampedModel.Meta):
        pass

    def __str__(self):
        return self.full_name


class ChildDiagnosis(UUIDModel):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="diagnoses")
    code = models.CharField(max_length=100)
    label = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.child_id}:{self.code}"


class ChildAccess(models.Model):
    """A therapist/center's grant onto one child. Created only by redeeming a
    ChildInvite — never directly, so a therapist can never grant themself
    access. Deleting this row IS the revoke (see done-when #2)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="access_grants")
    grantee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="child_accesses"
    )
    can_edit = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["child", "grantee"], name="unique_child_grantee")
        ]
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.grantee_id} -> {self.child_id} (edit={self.can_edit})"


def default_invite_expiry():
    from django.conf import settings as dj_settings

    return timezone.now() + timezone.timedelta(minutes=dj_settings.INVITE_TTL_MINUTES)


class ChildInvite(models.Model):
    """A parent-generated, short-lived, one-time code. A therapist must never
    discover children by browsing — this is the only way access starts."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="invites")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="created_invites"
    )
    code_hash = models.CharField(max_length=64, unique=True)
    can_edit = models.BooleanField(default=False)
    expires_at = models.DateTimeField(default=default_invite_expiry)
    redeemed_at = models.DateTimeField(null=True, blank=True)
    redeemed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="redeemed_invites",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"invite:{self.child_id}"

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def is_redeemed(self):
        return self.redeemed_at is not None
