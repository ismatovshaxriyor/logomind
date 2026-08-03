"""Async delivery — OTP SMS must never block the request that triggered it."""

from celery import shared_task

from .sms import get_backend


@shared_task
def send_otp_sms(phone: str, code: str):
    get_backend().send(phone, code)
