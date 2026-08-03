import uuid

import pytest
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Role, User

from .models import Child, ChildAccess, ChildInvite

pytestmark = pytest.mark.django_db


def _auth(api_client, user):
    access = RefreshToken.for_user(user).access_token
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")


def _parent(**kw):
    kw.setdefault("phone", f"+99890{uuid.uuid4().int % 10_000_000:07d}")
    return User.objects.create_user(role=Role.PARENT, **kw)


def _logoped(**kw):
    kw.setdefault("email", f"{uuid.uuid4()}@example.com")
    return User.objects.create_user(role=Role.LOGOPED, password="test-pass-12345", **kw)


class TestChildrenPush:
    def test_new_child_owned_by_pusher(self, api_client):
        parent = _parent()
        _auth(api_client, parent)
        child_id = str(uuid.uuid4())

        resp = api_client.post(
            "/api/v1/sync/children/",
            {
                "children": [
                    {"id": child_id, "full_name": "Aziza", "starting_level": 2},
                ],
                "child_diagnoses": [],
            },
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["children"]["accepted"] == [child_id]
        child = Child.objects.get(pk=child_id)
        assert child.owner_id == parent.id
        assert child.starting_level == 2

    def test_push_is_idempotent(self, api_client):
        parent = _parent()
        _auth(api_client, parent)
        child_id = str(uuid.uuid4())
        body = {
            "children": [{"id": child_id, "full_name": "Aziza", "starting_level": 1}],
            "child_diagnoses": [],
        }

        api_client.post("/api/v1/sync/children/", body, format="json")
        body["children"][0]["starting_level"] = 3
        resp = api_client.post("/api/v1/sync/children/", body, format="json")

        assert resp.status_code == 200
        assert Child.objects.filter(pk=child_id).count() == 1
        assert Child.objects.get(pk=child_id).starting_level == 3

    def test_stranger_cannot_edit_existing_child(self, api_client):
        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="Botir", starting_level=1)

        stranger = _logoped()
        _auth(api_client, stranger)

        resp = api_client.post(
            "/api/v1/sync/children/",
            {
                "children": [{"id": str(child.id), "full_name": "Hacked", "starting_level": 4}],
                "child_diagnoses": [],
            },
            format="json",
        )
        assert resp.status_code == 200  # batch itself never hard-fails
        assert resp.data["children"]["accepted"] == []
        assert resp.data["children"]["rejected"][0]["id"] == str(child.id)
        child.refresh_from_db()
        assert child.full_name == "Botir"

    def test_bad_row_rejected_good_row_accepted(self, api_client):
        parent = _parent()
        _auth(api_client, parent)
        good_id = str(uuid.uuid4())

        resp = api_client.post(
            "/api/v1/sync/children/",
            {
                "children": [
                    {"id": good_id, "full_name": "Ok", "starting_level": 2},
                    {"id": str(uuid.uuid4()), "full_name": "Bad", "starting_level": 9},
                ],
                "child_diagnoses": [],
            },
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["children"]["accepted"] == [good_id]
        assert len(resp.data["children"]["rejected"]) == 1


class TestChildAccessFlow:
    def _invite(self, api_client, owner, child, can_edit=False):
        _auth(api_client, owner)
        resp = api_client.post(
            f"/api/v1/children/{child.id}/invites/", {"can_edit": can_edit}, format="json"
        )
        assert resp.status_code == 201
        return resp.data["code"]

    def test_redeem_then_revoke(self, api_client):
        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="Kamila", starting_level=1)
        code = self._invite(api_client, owner, child, can_edit=True)

        logoped = _logoped()
        _auth(api_client, logoped)
        redeem = api_client.post("/api/v1/invites/redeem/", {"code": code}, format="json")
        assert redeem.status_code == 200

        caseload = api_client.get("/api/v1/caseload/")
        assert caseload.status_code == 200
        assert [c["id"] for c in caseload.data["results"]] == [str(child.id)]
        assert caseload.data["results"][0]["can_edit"] is True

        grant = ChildAccess.objects.get(child=child, grantee=logoped)
        _auth(api_client, owner)
        revoke = api_client.delete(f"/api/v1/children/{child.id}/access/{grant.id}/")
        assert revoke.status_code == 204

        _auth(api_client, logoped)
        caseload_after = api_client.get("/api/v1/caseload/")
        assert caseload_after.data["results"] == []

        direct = api_client.get(f"/api/v1/children/{child.id}/access/")
        assert direct.status_code == 404  # logoped isn't the owner, never was

    def test_owner_cannot_redeem_own_invite(self, api_client):
        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="Sardor", starting_level=1)
        code = self._invite(api_client, owner, child)

        _auth(api_client, owner)
        resp = api_client.post("/api/v1/invites/redeem/", {"code": code}, format="json")
        assert resp.status_code == 400

    def test_invite_cannot_be_redeemed_twice(self, api_client):
        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="Jasur", starting_level=1)
        code = self._invite(api_client, owner, child)

        first_grantee = _logoped()
        _auth(api_client, first_grantee)
        first = api_client.post("/api/v1/invites/redeem/", {"code": code}, format="json")
        assert first.status_code == 200

        second_grantee = _logoped()
        _auth(api_client, second_grantee)
        second = api_client.post("/api/v1/invites/redeem/", {"code": code}, format="json")
        assert second.status_code == 400

    def test_therapist_cannot_browse_for_children(self, api_client):
        owner = _parent()
        Child.objects.create(owner=owner, full_name="Hidden", starting_level=1)

        logoped = _logoped()
        _auth(api_client, logoped)
        caseload = api_client.get("/api/v1/caseload/")
        assert caseload.data["results"] == []


class TestChildDeleteOwnership:
    def test_owner_can_delete(self, api_client):
        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="Dilnoza", starting_level=1)
        _auth(api_client, owner)

        resp = api_client.delete(f"/api/v1/children/{child.id}/")
        assert resp.status_code == 204
        assert not Child.objects.filter(pk=child.id).exists()

    def test_edit_grantee_cannot_delete(self, api_client):
        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="Rustam", starting_level=1)
        logoped = _logoped()
        ChildAccess.objects.create(child=child, grantee=logoped, can_edit=True)

        _auth(api_client, logoped)
        resp = api_client.delete(f"/api/v1/children/{child.id}/")
        assert resp.status_code == 403
        assert Child.objects.filter(pk=child.id).exists()

    def test_expired_invite_rejected(self, api_client):
        from django.utils import timezone

        from .views import _hash_code

        owner = _parent()
        child = Child.objects.create(owner=owner, full_name="Expired", starting_level=1)
        code = "EXPIRED1"
        ChildInvite.objects.create(
            child=child,
            created_by=owner,
            code_hash=_hash_code(code),
            expires_at=timezone.now() - timezone.timedelta(minutes=1),
        )

        logoped = _logoped()
        _auth(api_client, logoped)
        resp = api_client.post("/api/v1/invites/redeem/", {"code": code}, format="json")
        assert resp.status_code == 400
