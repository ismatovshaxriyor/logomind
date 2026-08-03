"""Celery application for LogoMind.

Used for anything that must not block a request: sending OTP SMS codes,
and (later) content-pack import jobs.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("logomind")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
