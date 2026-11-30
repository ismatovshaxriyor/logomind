"""content_packs, exercises — server -> device only, read-only from the
app's point of view. See docs/contract/backend-map.md "The rule everything follows":
this never touches the progress path."""

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.common.models import TimeStampedModel, UUIDModel

from .validators import validate_archives, validate_document


class Channel(models.TextChoices):
    STABLE = "stable", "Stable"
    BETA = "beta", "Beta"


class ContentPack(UUIDModel):
    """A published version of the exercise catalogue. Only one pack per
    channel is `is_current` at a time — saving a new current pack demotes
    the previous one."""

    version = models.CharField(max_length=32)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.STABLE)
    # "sha256:<hex>" of the main media archive (see `archives`); blank if none.
    checksum = models.CharField(max_length=80, blank=True)
    # B2: downloadable media, kept out of the schema on purpose — which
    # archives exist is a publishing decision, not a migration. Keys: media,
    # audio_uz, audio_ru, audio_en; each {url, size_bytes, checksum}. Written
    # by `manage.py publish_media`.
    archives = models.JSONField(default=dict, blank=True, validators=[validate_archives])
    published_at = models.DateTimeField(default=timezone.now)
    is_current = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["version", "channel"], name="unique_pack_version_channel"
            )
        ]
        ordering = ("-published_at",)

    def __str__(self):
        return f"{self.channel}:{self.version}"

    def clean(self):
        super().clean()
        validate_archives(self.archives)  # field validators skip "empty" values such as []

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_current:
            ContentPack.objects.filter(channel=self.channel, is_current=True).exclude(
                pk=self.pk
            ).update(is_current=False)


class Exercise(UUIDModel, TimeStampedModel):
    """`document` is the single source of truth for exercise content — a
    content change must never be a schema migration. `module_code`, `level`,
    `diagnoses`, `age_min_months`/`age_max_months` are duplicated out of it
    purely so they can be indexed; `save()` always re-derives them, they are
    never set directly. See docs/contract/backend-map.md "Column rules that are not
    obvious"."""

    pack = models.ForeignKey(ContentPack, on_delete=models.CASCADE, related_name="exercises")
    slug = models.CharField(max_length=150, unique=True)
    document = models.JSONField()

    module_code = models.CharField(max_length=50, blank=True, editable=False)
    level = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        editable=False,
        validators=[MinValueValidator(1), MaxValueValidator(4)],
    )
    diagnoses = ArrayField(
        models.CharField(max_length=100), default=list, blank=True, editable=False
    )
    age_min_months = models.PositiveIntegerField(null=True, blank=True, editable=False)
    age_max_months = models.PositiveIntegerField(null=True, blank=True, editable=False)

    class Meta(TimeStampedModel.Meta):
        indexes = [
            GinIndex(fields=["diagnoses"]),
            models.Index(fields=["module_code", "level"]),
            models.Index(fields=["age_min_months", "age_max_months"]),
        ]

    def __str__(self):
        return self.slug

    def clean(self):
        super().clean()
        validate_document(self.document)

    def save(self, *args, **kwargs):
        doc = self.document or {}
        self.module_code = doc.get("module_code", "")
        self.level = doc.get("level")
        self.diagnoses = doc.get("diagnoses", [])
        age = doc.get("age_months") or {}
        self.age_min_months = age.get("min")
        self.age_max_months = age.get("max")
        super().save(*args, **kwargs)
