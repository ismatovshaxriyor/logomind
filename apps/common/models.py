"""Shared abstract models."""

import uuid

from django.db import models


class UUIDModel(models.Model):
    """Primary key generated client-side-compatible: UUIDv4, not a DB serial.

    Every table the device pushes to needs this — the row's identity is
    decided on the device (Drift/SQLite) at creation time, not by the server,
    so that a retried push is a no-op instead of a duplicate.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimeStampedModel(models.Model):
    """Adds self-managed `created_at` / `updated_at` fields."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ("-created_at",)
