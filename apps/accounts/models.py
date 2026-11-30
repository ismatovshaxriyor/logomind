"""Identity: replaces the Supabase auth.users + public.profiles split with a
single model. See docs/contract/backend-map.md "Identity"."""

import uuid

from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .managers import UserManager


class Role(models.TextChoices):
    PARENT = "parent", "Ota-ona"
    LOGOPED = "logoped", "Logoped"
    CENTER = "center", "Markaz"


class User(AbstractBaseUser, PermissionsMixin):
    """Email OR phone identifies an account — never neither.

    Parents sign in by phone OTP and frequently have no email. Logoped/center
    accounts sign in by email + password. `role` replaces `profiles.role`;
    there is no separate profile row or creation trigger to keep in sync.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, null=True, blank=True)
    phone = models.CharField(max_length=32, unique=True, null=True, blank=True)
    full_name = models.CharField(max_length=150, blank=True)
    role = models.CharField(max_length=10, choices=Role.choices)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    # Only relevant for createsuperuser (always a staff account with email);
    # OTP/email login are handled by dedicated serializers, not Django's
    # username/password auth flow.
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(email__isnull=False) | Q(phone__isnull=False),
                name="accounts_user_has_email_or_phone",
            )
        ]
        ordering = ("-date_joined",)

    def __str__(self):
        return self.full_name or self.email or self.phone or str(self.id)

    @property
    def is_parent(self):
        return self.role == Role.PARENT


class OtpCode(models.Model):
    """The pending phone OTP — at most one per phone.

    Only a keyed hash of the code is stored (apps.common.hashing). Rows are
    deleted on successful verify and by ``manage.py purge_expired`` once they
    expire. Lives in Postgres rather than a cache so that "expired" is an
    auditable, purgeable fact and survives a cache flush.
    """

    phone = models.CharField(max_length=32, unique=True)
    code_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        from apps.common.privacy import mask_phone

        return f"otp:{mask_phone(self.phone)}"
