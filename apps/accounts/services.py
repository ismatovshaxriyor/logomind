"""Account lifecycle operations that touch more than one table."""

from django.db import transaction
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .models import OtpCode, User


@transaction.atomic
def delete_account(user: User) -> None:
    """B10 — permanently delete a user and everything that hangs off them.

    Hard delete, no soft-delete flag. What goes is decided by the foreign
    keys (all ``CASCADE`` unless noted), so a new table that references the
    user or a child is covered automatically:

    * parent: their children, and through them diagnoses, sessions, answers,
      rewards, assessments, assignments, notes, access grants, invites;
    * logoped / center: their notes, assignments, grants, invites. Children
      they merely have access to belong to the parent and stay.

    Every refresh token the user holds is blacklisted first, so a token that
    leaked cannot outlive the account. SimpleJWT keeps the (now ownerless)
    outstanding-token rows so that blacklist stays effective until
    ``purge_expired`` flushes them after expiry.
    """
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)
    if user.phone:
        OtpCode.objects.filter(phone=user.phone).delete()
    user.delete()
