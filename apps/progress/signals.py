from django.db.models.signals import post_delete
from django.dispatch import receiver

from . import recordings
from .models import Recording


@receiver(post_delete, sender=Recording)
def delete_recording_file(sender, instance, **kwargs):
    """Any way a row disappears — the child, the account (B10), retention, the
    admin shell — takes its audio with it, once the delete has committed."""
    recordings.remove_after_commit(instance)
