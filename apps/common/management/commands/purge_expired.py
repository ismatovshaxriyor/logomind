"""Delete rows that have outlived their purpose. Run once a day from cron:

    docker compose exec -T web python manage.py purge_expired

* expired OTP codes (accounts.OtpCode)
* expired child invites, redeemed or not (children.ChildInvite) — the grant
  they created (ChildAccess) is unaffected
* voice recordings older than RECORDINGS_RETENTION_DAYS (progress.Recording
  and its file); 0 disables this
* expired JWT bookkeeping rows (SimpleJWT's flushexpiredtokens)

Idempotent, and safe to run at any time.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import OtpCode
from apps.children.models import ChildInvite
from apps.progress.models import Recording


class Command(BaseCommand):
    help = "Delete expired OTP codes, invites and JWT bookkeeping rows."

    def handle(self, **options):
        now = timezone.now()
        otp_count, _ = OtpCode.objects.filter(expires_at__lt=now).delete()
        invite_count, _ = ChildInvite.objects.filter(expires_at__lt=now).delete()
        recording_count = 0
        if settings.RECORDINGS_RETENTION_DAYS > 0:
            cutoff = now - timedelta(days=settings.RECORDINGS_RETENTION_DAYS)
            for recording in Recording.objects.filter(created_at__lt=cutoff).iterator():
                recording.delete()  # one by one: the signal removes the file
                recording_count += 1
        call_command("flushexpiredtokens", verbosity=0)
        self.stdout.write(
            self.style.SUCCESS(
                f"purge_expired: {otp_count} OTP, {invite_count} invite, "
                f"{recording_count} ovoz yozuvi o'chirildi."
            )
        )
