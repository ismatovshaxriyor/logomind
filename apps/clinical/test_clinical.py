"""Assignments and session notes: access matrix and edge cases."""

import uuid

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.clinical.models import Assignment, SessionNote
from apps.common.factories import ChildFactory, LogopedFactory, ParentFactory, auth, grant
from apps.progress.models import Session

pytestmark = pytest.mark.django_db

ROLES = ["owner", "editor", "reader", "stranger"]
ASSIGNMENTS = "/api/v1/assignments/"
NOTES = "/api/v1/notes/"


@pytest.fixture
def world():
    owner = ParentFactory()
    child = ChildFactory(owner=owner)
    editor, reader, stranger = LogopedFactory(), LogopedFactory(), LogopedFactory()
    grant(child, editor, can_edit=True)
    grant(child, reader, can_edit=False)
    return {
        "child": child,
        "owner": owner,
        "editor": editor,
        "reader": reader,
        "stranger": stranger,
    }


def make_assignment(world, by="editor", **kwargs):
    return Assignment.objects.create(
        child=world["child"], exercise_slug="greeting-1", assigned_by=world[by], **kwargs
    )


def make_note(world, by="editor", body="Yaxshi ishtirok etdi", **kwargs):
    return SessionNote.objects.create(child=world["child"], author=world[by], body=body, **kwargs)


class TestUnauthenticated:
    @pytest.mark.parametrize(
        ("method", "url"),
        [
            ("get", ASSIGNMENTS),
            ("post", ASSIGNMENTS),
            ("post", f"{ASSIGNMENTS}{uuid.uuid4()}/complete/"),
            ("get", NOTES),
            ("post", NOTES),
            ("get", f"{NOTES}{uuid.uuid4()}/"),
            ("patch", f"{NOTES}{uuid.uuid4()}/"),
            ("delete", f"{NOTES}{uuid.uuid4()}/"),
        ],
    )
    def test_401(self, api_client, method, url):
        assert getattr(api_client, method)(url).status_code == 401


class TestAssignmentsMatrix:
    @pytest.mark.parametrize(
        ("role", "status"),
        [("editor", 201), ("owner", 403), ("reader", 400), ("stranger", 400)],
    )
    def test_create(self, api_client, world, role, status):
        """Parents never assign (403 by role); a therapist needs `can_edit`."""
        auth(api_client, world[role])
        resp = api_client.post(
            ASSIGNMENTS,
            {"child": str(world["child"].id), "exercise_slug": "greeting-1"},
            format="json",
        )
        assert resp.status_code == status
        assert Assignment.objects.count() == (1 if status == 201 else 0)

    def test_center_may_assign_too(self, api_client, world):
        from apps.accounts.models import Role

        center = LogopedFactory(role=Role.CENTER)
        grant(world["child"], center, can_edit=True)
        auth(api_client, center)
        resp = api_client.post(
            ASSIGNMENTS,
            {"child": str(world["child"].id), "exercise_slug": "x"},
            format="json",
        )
        assert resp.status_code == 201

    def test_create_response_shape_and_defaults(self, api_client, world):
        auth(api_client, world["editor"])
        due = "2026-12-24T10:00:00Z"
        body = api_client.post(
            ASSIGNMENTS,
            {
                "child": str(world["child"].id),
                "exercise_slug": "s",
                "due_at": due,
                "note": "Har kuni",
            },
            format="json",
        ).json()
        assert set(body) == {
            "id", "child", "exercise_slug", "assigned_by", "due_at",
            "note", "created_at", "completed_at",
        }  # fmt: skip
        assert body["assigned_by"] == str(world["editor"].id)
        assert body["completed_at"] is None and body["note"] == "Har kuni"

    def test_assigned_by_cannot_be_forged(self, api_client, world):
        auth(api_client, world["editor"])
        resp = api_client.post(
            ASSIGNMENTS,
            {
                "child": str(world["child"].id),
                "exercise_slug": "s",
                "assigned_by": str(world["owner"].id),
                "completed_at": "2020-01-01T00:00:00Z",
            },
            format="json",
        )
        body = resp.json()
        assert body["assigned_by"] == str(world["editor"].id) and body["completed_at"] is None

    def test_unknown_and_forbidden_child_give_the_same_error(self, api_client, world):
        """No oracle for whether a child id exists."""
        auth(api_client, world["stranger"])
        real = api_client.post(
            ASSIGNMENTS, {"child": str(world["child"].id), "exercise_slug": "s"}, format="json"
        )
        fake = api_client.post(
            ASSIGNMENTS, {"child": str(uuid.uuid4()), "exercise_slug": "s"}, format="json"
        )
        assert real.status_code == fake.status_code == 400
        assert real.json() == fake.json()

    @pytest.mark.parametrize("role", ["owner", "editor", "reader"])
    def test_list_visible_to_everyone_with_read_access(self, api_client, world, role):
        make_assignment(world)
        auth(api_client, world[role])
        assert api_client.get(ASSIGNMENTS).json()["count"] == 1

    def test_stranger_sees_nothing(self, api_client, world):
        make_assignment(world)
        auth(api_client, world["stranger"])
        assert api_client.get(ASSIGNMENTS).json()["count"] == 0

    def test_filters(self, api_client, world):
        other_child = ChildFactory(owner=world["owner"])
        done = make_assignment(world, completed_at=timezone.now())
        open_ = make_assignment(world)
        elsewhere = Assignment.objects.create(
            child=other_child, exercise_slug="z", assigned_by=world["editor"]
        )
        auth(api_client, world["owner"])
        ids = lambda **q: {  # noqa: E731
            r["id"] for r in api_client.get(ASSIGNMENTS, q).json()["results"]
        }
        assert ids() == {str(done.id), str(open_.id), str(elsewhere.id)}
        assert ids(child=str(world["child"].id)) == {str(done.id), str(open_.id)}
        assert ids(outstanding="true") == {str(open_.id), str(elsewhere.id)}
        assert ids(child=str(world["child"].id), outstanding="true") == {str(open_.id)}

    def test_bad_child_filter_is_400(self, api_client, world):
        auth(api_client, world["owner"])
        assert api_client.get(ASSIGNMENTS, {"child": "nope"}).status_code == 400

    def test_paginated(self, api_client, world):
        for _ in range(21):
            make_assignment(world)
        auth(api_client, world["owner"])
        body = api_client.get(ASSIGNMENTS).json()
        assert body["count"] == 21 and len(body["results"]) == 20

    def test_no_n_plus_one(self, api_client, world, django_assert_max_num_queries):
        for _ in range(15):
            make_assignment(world)
        auth(api_client, world["owner"])
        with django_assert_max_num_queries(6):
            api_client.get(ASSIGNMENTS)

    def test_revoked_grantee_stops_seeing_assignments(self, api_client, world):
        make_assignment(world)
        world["child"].access_grants.filter(grantee=world["reader"]).delete()
        auth(api_client, world["reader"])
        assert api_client.get(ASSIGNMENTS).json()["count"] == 0


class TestAssignmentComplete:
    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 200), ("editor", 200), ("reader", 404), ("stranger", 404)]
    )
    def test_matrix(self, api_client, world, role, status):
        assignment = make_assignment(world)
        auth(api_client, world[role])
        resp = api_client.post(f"{ASSIGNMENTS}{assignment.id}/complete/")
        assert resp.status_code == status
        assignment.refresh_from_db()
        assert (assignment.completed_at is not None) is (status == 200)

    def test_first_completion_time_sticks(self, api_client, world):
        assignment = make_assignment(world)
        auth(api_client, world["owner"])
        first = api_client.post(f"{ASSIGNMENTS}{assignment.id}/complete/").json()
        second = api_client.post(f"{ASSIGNMENTS}{assignment.id}/complete/").json()
        assert first["completed_at"] == second["completed_at"] is not None

    def test_unknown_assignment_404(self, api_client, world):
        auth(api_client, world["owner"])
        assert api_client.post(f"{ASSIGNMENTS}{uuid.uuid4()}/complete/").status_code == 404

    def test_completed_assignment_leaves_the_outstanding_list(self, api_client, world):
        assignment = make_assignment(world)
        auth(api_client, world["owner"])
        assert api_client.get(ASSIGNMENTS, {"outstanding": "true"}).json()["count"] == 1
        api_client.post(f"{ASSIGNMENTS}{assignment.id}/complete/")
        assert api_client.get(ASSIGNMENTS, {"outstanding": "true"}).json()["count"] == 0


class TestNotesMatrix:
    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 201), ("editor", 201), ("reader", 400), ("stranger", 400)]
    )
    def test_create(self, api_client, world, role, status):
        auth(api_client, world[role])
        resp = api_client.post(
            NOTES, {"child": str(world["child"].id), "body": "Eslatma"}, format="json"
        )
        assert resp.status_code == status
        assert SessionNote.objects.count() == (1 if status == 201 else 0)
        if status == 201:
            assert resp.json()["author"] == str(world[role].id)

    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 200), ("editor", 200), ("reader", 200), ("stranger", 404)]
    )
    def test_retrieve(self, api_client, world, role, status):
        note = make_note(world)
        auth(api_client, world[role])
        assert api_client.get(f"{NOTES}{note.id}/").status_code == status

    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 200), ("editor", 200), ("reader", 403), ("stranger", 404)]
    )
    def test_patch(self, api_client, world, role, status):
        note = make_note(world)
        auth(api_client, world[role])
        resp = api_client.patch(f"{NOTES}{note.id}/", {"body": "Yangilandi"}, format="json")
        assert resp.status_code == status
        note.refresh_from_db()
        assert (note.body == "Yangilandi") is (status == 200)

    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 204), ("editor", 204), ("reader", 403), ("stranger", 404)]
    )
    def test_delete(self, api_client, world, role, status):
        note = make_note(world)
        auth(api_client, world[role])
        assert api_client.delete(f"{NOTES}{note.id}/").status_code == status
        assert SessionNote.objects.filter(pk=note.pk).exists() is (status != 204)

    @pytest.mark.parametrize("role", ["owner", "editor", "reader"])
    def test_list_for_readers(self, api_client, world, role):
        make_note(world)
        auth(api_client, world[role])
        body = api_client.get(NOTES).json()
        assert body["count"] == 1
        assert set(body["results"][0]) == {"id", "child", "author", "session", "body", "created_at"}

    def test_list_hides_other_childrens_notes(self, api_client, world):
        make_note(world)
        other = ChildFactory()
        SessionNote.objects.create(child=other, author=world["editor"], body="Boshqa bola")
        auth(api_client, world["owner"])
        assert api_client.get(NOTES).json()["count"] == 1
        auth(api_client, world["stranger"])
        assert api_client.get(NOTES).json()["count"] == 0

    def test_child_filter(self, api_client, world):
        other = ChildFactory(owner=world["owner"])
        make_note(world)
        SessionNote.objects.create(child=other, author=world["owner"], body="Ikkinchi bola")
        auth(api_client, world["owner"])
        assert api_client.get(NOTES).json()["count"] == 2
        assert api_client.get(NOTES, {"child": str(other.id)}).json()["count"] == 1
        assert api_client.get(NOTES, {"child": "nope"}).status_code == 400

    def test_put_is_not_offered(self, api_client, world):
        note = make_note(world)
        auth(api_client, world["owner"])
        resp = api_client.put(f"{NOTES}{note.id}/", {"child": str(world["child"].id), "body": "x"})
        assert resp.status_code == 405


class TestNoteBody:
    @pytest.mark.parametrize(
        ("body", "ok"),
        [
            ("x", True),
            ("x" * 4000, True),
            ("ё" * 4000, True),
            ("x" * 4001, False),
            ("", False),
            ("   \n ", False),
        ],
        ids=["1", "4000", "4000-cyrillic", "4001", "empty", "blank"],
    )
    def test_length_1_to_4000_is_a_400_not_a_500(self, api_client, world, body, ok):
        auth(api_client, world["owner"])
        resp = api_client.post(
            NOTES, {"child": str(world["child"].id), "body": body}, format="json"
        )
        assert resp.status_code == (201 if ok else 400)
        if not ok:
            assert "body" in resp.json()

    def test_patch_body_bounds(self, api_client, world):
        note = make_note(world)
        auth(api_client, world["editor"])
        assert (
            api_client.patch(f"{NOTES}{note.id}/", {"body": "y" * 4001}, format="json").status_code
            == 400
        )
        assert (
            api_client.patch(f"{NOTES}{note.id}/", {"body": ""}, format="json").status_code == 400
        )

    @pytest.mark.parametrize("body", ["", "x" * 4001])
    def test_the_database_enforces_it_too(self, world, body):
        with pytest.raises(IntegrityError), transaction.atomic():
            SessionNote.objects.create(child=world["child"], author=world["editor"], body=body)

    def test_boundaries_are_accepted_by_the_database(self, world):
        SessionNote.objects.create(child=world["child"], author=world["editor"], body="x")
        SessionNote.objects.create(child=world["child"], author=world["editor"], body="x" * 4000)


class TestNoteSession:
    def _session(self, child):
        return Session.objects.create(child=child, exercise_slug="x", started_at=timezone.now())

    def test_session_is_optional(self, api_client, world):
        auth(api_client, world["editor"])
        body = api_client.post(
            NOTES, {"child": str(world["child"].id), "body": "Hafta haqida"}, format="json"
        ).json()
        assert body["session"] is None

    def test_session_must_belong_to_the_child(self, api_client, world):
        foreign = self._session(ChildFactory(owner=world["owner"]))
        auth(api_client, world["editor"])
        resp = api_client.post(
            NOTES,
            {"child": str(world["child"].id), "session": str(foreign.id), "body": "x"},
            format="json",
        )
        assert resp.status_code == 400 and "session" in resp.json()

    def test_deleting_a_session_keeps_the_note(self, world):
        session = self._session(world["child"])
        note = make_note(world, session=session)
        session.delete()
        note.refresh_from_db()
        assert note.session_id is None and note.body

    def test_patching_session_is_checked_against_the_notes_child(self, api_client, world):
        note = make_note(world)
        foreign = self._session(ChildFactory())
        own = self._session(world["child"])
        auth(api_client, world["editor"])
        assert (
            api_client.patch(
                f"{NOTES}{note.id}/", {"session": str(foreign.id)}, format="json"
            ).status_code
            == 400
        )
        assert (
            api_client.patch(
                f"{NOTES}{note.id}/", {"session": str(own.id)}, format="json"
            ).status_code
            == 200
        )

    def test_a_note_cannot_be_moved_to_another_child(self, api_client, world):
        note = make_note(world)
        mine_too = ChildFactory(owner=world["owner"])
        grant(mine_too, world["editor"], can_edit=True)
        auth(api_client, world["editor"])
        resp = api_client.patch(f"{NOTES}{note.id}/", {"child": str(mine_too.id)}, format="json")
        assert resp.status_code == 400
        note.refresh_from_db()
        assert note.child_id == world["child"].id

    def test_author_cannot_be_forged(self, api_client, world):
        auth(api_client, world["editor"])
        body = api_client.post(
            NOTES,
            {"child": str(world["child"].id), "body": "x", "author": str(world["owner"].id)},
            format="json",
        ).json()
        assert body["author"] == str(world["editor"].id)
