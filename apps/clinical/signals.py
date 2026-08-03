"""Pushes a same-account WebSocket event when a therapist creates an
assignment or a note — a convenience layered on top of sync, never a
replacement for it. See apps.common.consumers."""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Assignment, SessionNote


def _notify(user_id, payload):
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    async_to_sync(channel_layer.group_send)(
        f"user_{user_id}", {"type": "notify", "payload": payload}
    )


@receiver(post_save, sender=Assignment)
def notify_assignment_created(sender, instance, created, **kwargs):
    if created:
        _notify(
            instance.child.owner_id,
            {
                "event": "assignment_created",
                "assignment_id": str(instance.id),
                "child_id": str(instance.child_id),
                "exercise_slug": instance.exercise_slug,
            },
        )


@receiver(post_save, sender=SessionNote)
def notify_note_created(sender, instance, created, **kwargs):
    if created:
        _notify(
            instance.child.owner_id,
            {
                "event": "session_note_created",
                "note_id": str(instance.id),
                "child_id": str(instance.child_id),
            },
        )
