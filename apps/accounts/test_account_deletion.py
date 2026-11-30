"""B10 — DELETE /api/v1/auth/me/."""

import uuid

import pytest
from django.apps import apps
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import OtpCode, User
from apps.children.models import Child, ChildAccess, ChildDiagnosis, ChildInvite
from apps.clinical.models import Assignment, SessionNote
from apps.common.factories import ChildFactory, LogopedFactory, ParentFactory, auth
from apps.progress.models import Answer, Assessment, Reward, Session

pytestmark = pytest.mark.django_db

URL = "/api/v1/auth/me/"
CHILD_SCOPED = (
    Child,
    ChildDiagnosis,
    ChildAccess,
    ChildInvite,
    Session,
    Answer,
    Reward,
    Assessment,
    Assignment,
    SessionNote,
)


def _populate(child, logoped):
    """Every table that can hang off a child, filled in."""
    now = timezone.now()
    ChildDiagnosis.objects.create(child=child, code="apraxia")
    session = Session.objects.create(child=child, exercise_slug="ex", started_at=now)
    Answer.objects.create(
        session=session, round_index=0, is_correct=True, response={}, answered_at=now
    )
    Reward.objects.create(child=child, session=session, kind="star", awarded_at=now)
    Assessment.objects.create(
        child=child, intake_band="foundation", assessed_at=now, assessed_by=logoped
    )
    ChildAccess.objects.create(child=child, grantee=logoped, can_edit=True)
    ChildInvite.objects.create(child=child, created_by=child.owner, code_hash=uuid.uuid4().hex * 2)
    Assignment.objects.create(child=child, exercise_slug="ex", assigned_by=logoped)
    SessionNote.objects.create(child=child, author=logoped, session=session, body="Eslatma")
    return session


def _rows_pointing_at(instance):
    """Every row in the database with a foreign key to ``instance``."""
    found = []
    for rel in instance._meta.related_objects:
        if not rel.auto_created or rel.concrete:
            continue
        model = rel.related_model
        if model._meta.app_label == "token_blacklist" and model is not OutstandingToken:
            continue
        count = model.objects.filter(**{rel.field.name: instance.pk}).count()
        if count:
            found.append((model.__name__, count))
    return found


class TestParentDeletion:
    def test_requires_auth(self, api_client):
        assert api_client.delete(URL).status_code == 401

    def test_returns_204_and_no_body(self, api_client):
        parent = ParentFactory()
        auth(api_client, parent)
        resp = api_client.delete(URL)
        assert resp.status_code == 204
        assert resp.content == b""

    def test_nothing_belonging_to_the_user_survives(self, api_client):
        parent = ParentFactory()
        logoped = LogopedFactory()
        child_a = ChildFactory(owner=parent)
        child_b = ChildFactory(owner=parent)
        for child in (child_a, child_b):
            _populate(child, logoped)
        OtpCode.objects.create(phone=parent.phone, code_hash="x", expires_at=timezone.now())
        RefreshToken.for_user(parent)
        auth(api_client, parent)
        parent_id, phone = parent.id, parent.phone

        assert api_client.delete(URL).status_code == 204

        assert not User.objects.filter(pk=parent_id).exists()
        assert not OtpCode.objects.filter(phone=phone).exists()
        for model in CHILD_SCOPED:
            assert model.objects.count() == 0, f"{model.__name__} rows survived"
        # No FK anywhere in the schema still references the deleted user.
        for model in apps.get_models():
            for field in model._meta.concrete_fields:
                if field.is_relation and field.related_model is User:
                    assert not model.objects.filter(
                        **{field.name: parent_id}
                    ).exists(), f"{model.__name__}.{field.name} still points at the user"
        # The logoped (a different person) is untouched.
        assert User.objects.filter(pk=logoped.pk).exists()

    def test_other_peoples_data_is_untouched(self, api_client):
        parent, other_parent, logoped = ParentFactory(), ParentFactory(), LogopedFactory()
        _populate(ChildFactory(owner=parent), logoped)
        other_child = ChildFactory(owner=other_parent)
        _populate(other_child, logoped)
        auth(api_client, parent)
        assert api_client.delete(URL).status_code == 204
        assert Child.objects.filter(pk=other_child.pk).exists()
        assert Session.objects.filter(child=other_child).count() == 1
        assert SessionNote.objects.filter(child=other_child).count() == 1
        assert ChildAccess.objects.filter(child=other_child).count() == 1

    def test_all_refresh_tokens_are_blacklisted(self, api_client):
        parent = ParentFactory()
        refresh_tokens = [RefreshToken.for_user(parent) for _ in range(3)]
        auth(api_client, parent)
        assert api_client.delete(URL).status_code == 204

        assert not OutstandingToken.objects.filter(user__isnull=False).exists()
        # +1: the `auth()` helper mints its own refresh token for the access token.
        assert BlacklistedToken.objects.count() == len(refresh_tokens) + 1
        for token in refresh_tokens:
            resp = APIClient().post("/api/v1/auth/refresh/", {"refresh": str(token)})
            assert resp.status_code == 401

    def test_old_access_token_is_dead(self, api_client):
        parent = ParentFactory()
        auth(api_client, parent)
        api_client.delete(URL)
        assert api_client.get(URL).status_code == 401

    def test_deleting_twice_is_401_not_a_crash(self, api_client):
        parent = ParentFactory()
        auth(api_client, parent)
        assert api_client.delete(URL).status_code == 204
        assert api_client.delete(URL).status_code == 401


class TestLogopedDeletion:
    def test_own_notes_assignments_and_grants_go_children_stay(self, api_client):
        parent = ParentFactory()
        logoped, other_logoped = LogopedFactory(), LogopedFactory()
        child = ChildFactory(owner=parent)
        session = _populate(child, logoped)
        ChildAccess.objects.create(child=child, grantee=other_logoped)
        SessionNote.objects.create(child=child, author=other_logoped, body="Boshqa")
        auth(api_client, logoped)

        assert api_client.delete(URL).status_code == 204

        assert not User.objects.filter(pk=logoped.pk).exists()
        assert Child.objects.filter(pk=child.pk).exists()
        assert Session.objects.filter(pk=session.pk).exists()
        assert Answer.objects.filter(session=session).exists()
        assert not SessionNote.objects.filter(author_id=logoped.pk).exists()
        assert not Assignment.objects.filter(assigned_by_id=logoped.pk).exists()
        assert not ChildAccess.objects.filter(grantee_id=logoped.pk).exists()
        # Other people's records on that child stay.
        assert SessionNote.objects.filter(author=other_logoped).count() == 1
        assert ChildAccess.objects.filter(grantee=other_logoped).count() == 1
        # The parent's child no longer lists the deleted therapist.
        assert _rows_pointing_at(logoped) == []

    def test_assessment_by_deleted_logoped_keeps_the_childs_record(self, api_client):
        logoped = LogopedFactory()
        child = ChildFactory()
        _populate(child, logoped)
        auth(api_client, logoped)
        api_client.delete(URL)
        assessment = Assessment.objects.get(child=child)
        assert assessment.assessed_by_id is None
