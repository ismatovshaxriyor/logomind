import uuid

import pytest
from django.db import IntegrityError
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Role, User
from apps.children.models import Child, ChildAccess
from apps.progress.models import Session

from .models import Assignment, SessionNote

pytestmark = pytest.mark.django_db


def _auth(api_client, user):
    access = RefreshToken.for_user(user).access_token
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")


def _parent():
    return User.objects.create_user(
        role=Role.PARENT, phone=f"+99890{uuid.uuid4().int % 10_000_000:07d}"
    )


def _logoped():
    return User.objects.create_user(
        role=Role.LOGOPED, email=f"{uuid.uuid4()}@example.com", password="test-pass-12345"
    )


def _child_with_grant(can_edit=True):
    owner = _parent()
    child = Child.objects.create(owner=owner, full_name="Bola", starting_level=1)
    logoped = _logoped()
    ChildAccess.objects.create(child=child, grantee=logoped, can_edit=can_edit)
    return owner, child, logoped


class TestAssignments:
    def test_assignment_visible_to_parent_after_one_sync_and_disappears_when_done(self, api_client):
        owner, child, logoped = _child_with_grant()

        _auth(api_client, logoped)
        create = api_client.post(
            "/api/v1/assignments/",
            {"child": str(child.id), "exercise_slug": "greeting-1", "note": "Uyga vazifa"},
            format="json",
        )
        assert create.status_code == 201
        assignment_id = create.data["id"]

        _auth(api_client, owner)
        outstanding = api_client.get("/api/v1/assignments/?outstanding=true")
        assert [a["id"] for a in outstanding.data["results"]] == [assignment_id]

        complete = api_client.post(f"/api/v1/assignments/{assignment_id}/complete/")
        assert complete.status_code == 200
        assert complete.data["completed_at"] is not None

        outstanding_after = api_client.get("/api/v1/assignments/?outstanding=true")
        assert outstanding_after.data["results"] == []

    def test_complete_is_idempotent(self, api_client):
        owner, child, logoped = _child_with_grant()
        assignment = Assignment.objects.create(
            child=child, exercise_slug="ex-1", assigned_by=logoped
        )
        _auth(api_client, owner)

        first = api_client.post(f"/api/v1/assignments/{assignment.id}/complete/")
        first_time = first.data["completed_at"]
        second = api_client.post(f"/api/v1/assignments/{assignment.id}/complete/")
        assert second.data["completed_at"] == first_time

    def test_parent_cannot_create_assignment(self, api_client):
        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="X", starting_level=1)
        _auth(api_client, owner)

        resp = api_client.post(
            "/api/v1/assignments/",
            {"child": str(child.id), "exercise_slug": "ex-1"},
            format="json",
        )
        assert resp.status_code == 403

    def test_read_only_grantee_cannot_assign(self, api_client):
        owner, child, logoped = _child_with_grant(can_edit=False)
        _auth(api_client, logoped)

        resp = api_client.post(
            "/api/v1/assignments/",
            {"child": str(child.id), "exercise_slug": "ex-1"},
            format="json",
        )
        assert resp.status_code == 400  # can_write_child fails inside the serializer


class TestSessionNotes:
    def test_note_survives_session_deletion(self, api_client):
        owner, child, logoped = _child_with_grant()
        session = Session.objects.create(
            child=child, exercise_slug="ex-1", started_at=timezone.now()
        )

        _auth(api_client, logoped)
        create = api_client.post(
            "/api/v1/notes/",
            {"child": str(child.id), "session": str(session.id), "body": "Yaxshi hafta o'tdi."},
            format="json",
        )
        assert create.status_code == 201
        note_id = create.data["id"]

        session.delete()

        note = SessionNote.objects.get(pk=note_id)
        assert note.session_id is None
        assert SessionNote.objects.filter(pk=note_id).exists()

    def test_note_without_session_allowed(self, api_client):
        owner, child, logoped = _child_with_grant()
        _auth(api_client, logoped)

        resp = api_client.post(
            "/api/v1/notes/",
            {"child": str(child.id), "body": "Haftalik umumiy kuzatuv."},
            format="json",
        )
        assert resp.status_code == 201

    def test_body_length_validated_at_db_level(self, api_client):
        owner, child, logoped = _child_with_grant()
        with pytest.raises(IntegrityError):
            SessionNote.objects.create(child=child, author=logoped, body="")

    def test_read_only_grantee_can_read_not_write(self, api_client):
        owner, child, logoped = _child_with_grant(can_edit=False)
        note = SessionNote.objects.create(child=child, author=owner, body="Ona yozgan eslatma.")

        _auth(api_client, logoped)
        read = api_client.get(f"/api/v1/notes/?child={child.id}")
        assert read.status_code == 200
        assert len(read.data["results"]) == 1

        write = api_client.post(
            "/api/v1/notes/", {"child": str(child.id), "body": "yozmoqchiman"}, format="json"
        )
        assert write.status_code == 400

        edit = api_client.patch(
            f"/api/v1/notes/{note.id}/", {"body": "o'zgartirish"}, format="json"
        )
        assert edit.status_code == 403
