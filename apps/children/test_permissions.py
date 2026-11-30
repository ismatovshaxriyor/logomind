"""Access matrix for every child endpoint.

Four kinds of caller, always: the owner, a grantee with ``can_edit``, a
read-only grantee, and a stranger (plus no credentials at all -> 401).
"""

import uuid

import pytest
from django.utils import timezone

from apps.children.models import Child, ChildAccess, ChildDiagnosis, ChildInvite
from apps.common.factories import ChildFactory, LogopedFactory, ParentFactory, auth, grant

pytestmark = pytest.mark.django_db

ROLES = ["owner", "editor", "reader", "stranger"]


@pytest.fixture
def world():
    """A child with an owner, one editor grantee, one read-only grantee and
    one stranger."""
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


def _push_children(api_client, rows, diagnoses=()):
    return api_client.post(
        "/api/v1/sync/children/",
        {"children": list(rows), "child_diagnoses": list(diagnoses)},
        format="json",
    )


class TestUnauthenticated:
    @pytest.mark.parametrize(
        ("method", "url"),
        [
            ("post", "/api/v1/sync/children/"),
            ("delete", "/api/v1/children/{c}/"),
            ("post", "/api/v1/children/{c}/invites/"),
            ("post", "/api/v1/invites/redeem/"),
            ("get", "/api/v1/children/{c}/access/"),
            ("delete", "/api/v1/children/{c}/access/{g}/"),
            ("get", "/api/v1/caseload/"),
        ],
    )
    def test_401(self, api_client, world, method, url):
        url = url.format(c=world["child"].id, g=uuid.uuid4())
        assert getattr(api_client, method)(url).status_code == 401


class TestPushMatrix:
    """sync/children — updating an EXISTING child."""

    @pytest.mark.parametrize(
        ("role", "accepted"),
        [("owner", True), ("editor", True), ("reader", False), ("stranger", False)],
    )
    def test_update_existing_child(self, api_client, world, role, accepted):
        auth(api_client, world[role])
        child = world["child"]
        resp = _push_children(
            api_client,
            [{"id": str(child.id), "full_name": "Yangi ism", "starting_level": 3}],
        )
        assert resp.status_code == 200
        result = resp.json()["children"]
        child.refresh_from_db()
        if accepted:
            assert result["accepted"] == [str(child.id)] and result["rejected"] == []
            assert child.full_name == "Yangi ism"
        else:
            assert result["accepted"] == []
            assert result["rejected"][0]["id"] == str(child.id)
            assert child.full_name == "Test Bola"  # untouched

    def test_owner_never_changes_when_a_grantee_pushes(self, api_client, world):
        auth(api_client, world["editor"])
        child = world["child"]
        _push_children(api_client, [{"id": str(child.id), "full_name": "X", "starting_level": 1}])
        child.refresh_from_db()
        assert child.owner_id == world["owner"].id

    @pytest.mark.parametrize(
        ("role", "accepted"),
        [("owner", True), ("editor", True), ("reader", False), ("stranger", False)],
    )
    def test_diagnosis_matrix(self, api_client, world, role, accepted):
        auth(api_client, world[role])
        diagnosis_id = str(uuid.uuid4())
        resp = _push_children(
            api_client,
            [],
            [{"id": diagnosis_id, "child_id": str(world["child"].id), "code": "apraxia"}],
        )
        result = resp.json()["child_diagnoses"]
        assert (result["accepted"] == [diagnosis_id]) is accepted
        assert ChildDiagnosis.objects.filter(pk=diagnosis_id).exists() is accepted


class TestPushHardening:
    def test_cannot_hijack_another_childs_diagnosis_by_id(self, api_client):
        """A diagnosis id is globally unique; pushing it under *my* child must
        not overwrite the row that belongs to someone else's child."""
        victim = ChildFactory()
        diagnosis = ChildDiagnosis.objects.create(child=victim, code="apraxia", label="Asl")
        attacker = ParentFactory()
        mine = ChildFactory(owner=attacker)
        auth(api_client, attacker)

        resp = _push_children(
            api_client,
            [],
            [{"id": str(diagnosis.id), "child_id": str(mine.id), "code": "hacked", "label": "X"}],
        )
        assert resp.status_code == 200
        result = resp.json()["child_diagnoses"]
        assert result["accepted"] == []
        assert result["rejected"][0]["id"] == str(diagnosis.id)
        diagnosis.refresh_from_db()
        assert (diagnosis.code, diagnosis.label, diagnosis.child_id) == (
            "apraxia",
            "Asl",
            victim.id,
        )

    def test_same_child_twice_in_one_batch_does_not_crash(self, api_client):
        parent = ParentFactory()
        auth(api_client, parent)
        child_id = str(uuid.uuid4())
        resp = _push_children(
            api_client,
            [
                {"id": child_id, "full_name": "Birinchi", "starting_level": 1},
                {"id": child_id, "full_name": "Ikkinchi", "starting_level": 2},
            ],
        )
        assert resp.status_code == 200
        assert Child.objects.get(pk=child_id).full_name == "Ikkinchi"  # last write wins

    def test_same_diagnosis_twice_in_one_batch_does_not_crash(self, api_client):
        parent = ParentFactory()
        child = ChildFactory(owner=parent)
        auth(api_client, parent)
        diagnosis_id = str(uuid.uuid4())
        row = {"id": diagnosis_id, "child_id": str(child.id), "code": "a"}
        resp = _push_children(api_client, [], [row, {**row, "code": "b"}])
        assert resp.status_code == 200
        assert ChildDiagnosis.objects.get(pk=diagnosis_id).code == "b"

    def test_new_child_and_its_diagnosis_in_one_call(self, api_client):
        parent = ParentFactory()
        auth(api_client, parent)
        child_id, diagnosis_id = str(uuid.uuid4()), str(uuid.uuid4())
        resp = _push_children(
            api_client,
            [{"id": child_id, "full_name": "Bola", "starting_level": 2}],
            [{"id": diagnosis_id, "child_id": child_id, "code": "dyslalia"}],
        )
        body = resp.json()
        assert body["children"]["accepted"] == [child_id]
        assert body["child_diagnoses"]["accepted"] == [diagnosis_id]

    @pytest.mark.parametrize("level", [0, 5, "3x", None])
    def test_starting_level_must_be_1_to_4(self, api_client, level):
        auth(api_client, ParentFactory())
        row = {"id": str(uuid.uuid4()), "full_name": "B", "starting_level": level}
        result = _push_children(api_client, [row]).json()["children"]
        assert result["accepted"] == [] and len(result["rejected"]) == 1

    @pytest.mark.parametrize("body", ["[]", '"x"', "null", '{"children": "x"}'])
    def test_malformed_body_is_a_real_400(self, api_client, body):
        auth(api_client, ParentFactory())
        resp = api_client.post("/api/v1/sync/children/", data=body, content_type="application/json")
        assert resp.status_code == 400

    def test_empty_batch_is_fine(self, api_client):
        auth(api_client, ParentFactory())
        resp = _push_children(api_client, [])
        assert resp.status_code == 200
        assert resp.json()["children"] == {"accepted": [], "rejected": []}

    def test_batch_of_many_rows_uses_a_constant_number_of_queries(
        self, api_client, django_assert_max_num_queries
    ):
        parent = ParentFactory()
        auth(api_client, parent)
        rows = [
            {"id": str(uuid.uuid4()), "full_name": f"B{i}", "starting_level": 1} for i in range(40)
        ]
        with django_assert_max_num_queries(25):
            resp = _push_children(api_client, rows)
        assert len(resp.json()["children"]["accepted"]) == 40


class TestDeleteMatrix:
    @pytest.mark.parametrize(
        ("role", "status"),
        [("owner", 204), ("editor", 403), ("reader", 403), ("stranger", 403)],
    )
    def test_only_the_owner_deletes(self, api_client, world, role, status):
        auth(api_client, world[role])
        resp = api_client.delete(f"/api/v1/children/{world['child'].id}/")
        assert resp.status_code == status
        assert Child.objects.filter(pk=world["child"].id).exists() is (status != 204)

    def test_unknown_child_is_404(self, api_client, world):
        auth(api_client, world["owner"])
        assert api_client.delete(f"/api/v1/children/{uuid.uuid4()}/").status_code == 404

    def test_delete_cascades_to_grants_and_invites(self, api_client, world):
        ChildInvite.objects.create(
            child=world["child"], created_by=world["owner"], code_hash="h" * 64
        )
        auth(api_client, world["owner"])
        api_client.delete(f"/api/v1/children/{world['child'].id}/")
        assert ChildAccess.objects.count() == 0
        assert ChildInvite.objects.count() == 0


class TestInviteCreateMatrix:
    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 201), ("editor", 404), ("reader", 404), ("stranger", 404)]
    )
    def test_only_owner_creates_invites(self, api_client, world, role, status):
        auth(api_client, world[role])
        resp = api_client.post(f"/api/v1/children/{world['child'].id}/invites/")
        assert resp.status_code == status

    def test_response_shape_and_hash_at_rest(self, api_client, world, settings):
        auth(api_client, world["owner"])
        resp = api_client.post(
            f"/api/v1/children/{world['child'].id}/invites/", {"can_edit": True}, format="json"
        )
        body = resp.json()
        assert set(body) == {"code", "can_edit", "expires_at"}
        assert len(body["code"]) == 8 and body["can_edit"] is True
        invite = ChildInvite.objects.get()
        assert body["code"] not in invite.code_hash and len(invite.code_hash) == 64
        ttl = invite.expires_at - invite.created_at
        assert abs(ttl.total_seconds() - settings.INVITE_TTL_MINUTES * 60) < 5

    def test_can_edit_defaults_to_false(self, api_client, world):
        auth(api_client, world["owner"])
        resp = api_client.post(f"/api/v1/children/{world['child'].id}/invites/")
        assert resp.json()["can_edit"] is False


class TestAccessListAndRevokeMatrix:
    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 200), ("editor", 404), ("reader", 404), ("stranger", 404)]
    )
    def test_access_list(self, api_client, world, role, status):
        auth(api_client, world[role])
        resp = api_client.get(f"/api/v1/children/{world['child'].id}/access/")
        assert resp.status_code == status

    def test_access_list_shape(self, api_client, world):
        auth(api_client, world["owner"])
        body = api_client.get(f"/api/v1/children/{world['child'].id}/access/").json()
        assert body["count"] == 2
        row = body["results"][0]
        assert set(row) == {
            "id",
            "grantee_id",
            "grantee_name",
            "grantee_role",
            "can_edit",
            "created_at",
        }

    @pytest.mark.parametrize(
        ("role", "status"), [("owner", 204), ("editor", 404), ("reader", 404), ("stranger", 404)]
    )
    def test_revoke(self, api_client, world, role, status):
        grant_row = ChildAccess.objects.get(child=world["child"], grantee=world["reader"])
        auth(api_client, world[role])
        resp = api_client.delete(f"/api/v1/children/{world['child'].id}/access/{grant_row.id}/")
        assert resp.status_code == status
        assert ChildAccess.objects.filter(pk=grant_row.pk).exists() is (status != 204)

    def test_revoking_a_missing_grant_is_404(self, api_client, world):
        auth(api_client, world["owner"])
        url = f"/api/v1/children/{world['child'].id}/access/{uuid.uuid4()}/"
        assert api_client.delete(url).status_code == 404

    def test_cannot_revoke_a_grant_of_another_childs_via_my_child(self, api_client, world):
        other = ChildFactory()
        foreign = grant(other, LogopedFactory())
        auth(api_client, world["owner"])
        url = f"/api/v1/children/{world['child'].id}/access/{foreign.id}/"
        assert api_client.delete(url).status_code == 404
        assert ChildAccess.objects.filter(pk=foreign.pk).exists()


class TestRedeem:
    def _invite(self, api_client, child, owner, can_edit=False):
        auth(api_client, owner)
        resp = api_client.post(
            f"/api/v1/children/{child.id}/invites/", {"can_edit": can_edit}, format="json"
        )
        return resp.json()["code"]

    @pytest.mark.parametrize("can_edit", [False, True])
    def test_redeem_creates_the_grant(self, api_client, can_edit):
        owner, logoped, child = ParentFactory(), LogopedFactory(), None
        child = ChildFactory(owner=owner)
        code = self._invite(api_client, child, owner, can_edit)
        auth(api_client, logoped)
        resp = api_client.post("/api/v1/invites/redeem/", {"code": code})
        assert resp.status_code == 200
        assert resp.json() == {"child_id": str(child.id), "can_edit": can_edit}
        assert ChildAccess.objects.get(child=child, grantee=logoped).can_edit is can_edit
        invite = ChildInvite.objects.get()
        assert invite.redeemed_by_id == logoped.id and invite.redeemed_at is not None

    def test_code_is_case_and_space_insensitive(self, api_client):
        owner, logoped = ParentFactory(), LogopedFactory()
        child = ChildFactory(owner=owner)
        code = self._invite(api_client, child, owner)
        auth(api_client, logoped)
        resp = api_client.post("/api/v1/invites/redeem/", {"code": f" {code.lower()} "})
        assert resp.status_code == 200

    def test_wrong_code(self, api_client):
        auth(api_client, LogopedFactory())
        resp = api_client.post("/api/v1/invites/redeem/", {"code": "NOSUCH00"})
        assert resp.status_code == 400
        assert resp.json() == {
            "code": ["Kod noto'g'ri, muddati o'tgan yoki allaqachon ishlatilgan."]
        }

    def test_missing_code(self, api_client):
        auth(api_client, LogopedFactory())
        assert api_client.post("/api/v1/invites/redeem/", {}).status_code == 400

    def test_expired(self, api_client):
        owner, logoped = ParentFactory(), LogopedFactory()
        child = ChildFactory(owner=owner)
        code = self._invite(api_client, child, owner)
        ChildInvite.objects.update(expires_at=timezone.now() - timezone.timedelta(seconds=1))
        auth(api_client, logoped)
        assert api_client.post("/api/v1/invites/redeem/", {"code": code}).status_code == 400
        assert not ChildAccess.objects.filter(grantee=logoped).exists()

    def test_second_redeem_by_someone_else_fails(self, api_client):
        owner, first, second = ParentFactory(), LogopedFactory(), LogopedFactory()
        child = ChildFactory(owner=owner)
        code = self._invite(api_client, child, owner)
        auth(api_client, first)
        assert api_client.post("/api/v1/invites/redeem/", {"code": code}).status_code == 200
        auth(api_client, second)
        assert api_client.post("/api/v1/invites/redeem/", {"code": code}).status_code == 400
        assert not ChildAccess.objects.filter(grantee=second).exists()

    def test_owner_cannot_redeem_own_invite(self, api_client):
        owner = ParentFactory()
        child = ChildFactory(owner=owner)
        code = self._invite(api_client, child, owner)
        resp = api_client.post("/api/v1/invites/redeem/", {"code": code})
        assert resp.status_code == 400
        assert not ChildAccess.objects.exists()
        assert ChildInvite.objects.get().redeemed_at is None  # not spent by the mistake


class TestCaseload:
    def test_grantees_see_their_children_with_can_edit(self, api_client, world):
        auth(api_client, world["editor"])
        body = api_client.get("/api/v1/caseload/").json()
        assert body["count"] == 1
        assert body["results"][0] == {
            "id": str(world["child"].id),
            "full_name": "Test Bola",
            "birth_date": None,
            "starting_level": 1,
            "can_edit": True,
        }
        auth(api_client, world["reader"])
        assert api_client.get("/api/v1/caseload/").json()["results"][0]["can_edit"] is False

    @pytest.mark.parametrize("role", ["owner", "stranger"])
    def test_owner_and_strangers_have_an_empty_caseload(self, api_client, world, role):
        auth(api_client, world[role])
        assert api_client.get("/api/v1/caseload/").json()["count"] == 0

    def test_revocation_empties_the_caseload_immediately(self, api_client, world):
        grant_row = ChildAccess.objects.get(child=world["child"], grantee=world["reader"])
        auth(api_client, world["reader"])
        assert api_client.get("/api/v1/caseload/").json()["count"] == 1
        auth(api_client, world["owner"])
        api_client.delete(f"/api/v1/children/{world['child'].id}/access/{grant_row.id}/")
        auth(api_client, world["reader"])
        assert api_client.get("/api/v1/caseload/").json()["count"] == 0

    def test_full_flow_invite_redeem_caseload_revoke(self, api_client):
        owner, logoped = ParentFactory(), LogopedFactory()
        child = ChildFactory(owner=owner)
        auth(api_client, owner)
        code = api_client.post(f"/api/v1/children/{child.id}/invites/").json()["code"]
        auth(api_client, logoped)
        assert api_client.get("/api/v1/caseload/").json()["count"] == 0
        api_client.post("/api/v1/invites/redeem/", {"code": code})
        assert api_client.get("/api/v1/caseload/").json()["count"] == 1
        auth(api_client, owner)
        grant_id = api_client.get(f"/api/v1/children/{child.id}/access/").json()["results"][0]["id"]
        assert (
            api_client.delete(f"/api/v1/children/{child.id}/access/{grant_id}/").status_code == 204
        )
        auth(api_client, logoped)
        assert api_client.get("/api/v1/caseload/").json()["count"] == 0

    def test_caseload_is_paginated_20(self, api_client):
        logoped = LogopedFactory()
        for _ in range(21):
            grant(ChildFactory(), logoped)
        auth(api_client, logoped)
        body = api_client.get("/api/v1/caseload/").json()
        assert body["count"] == 21 and len(body["results"]) == 20 and body["next"]

    def test_no_n_plus_one(self, api_client, django_assert_max_num_queries):
        logoped = LogopedFactory()
        for _ in range(15):
            grant(ChildFactory(), logoped)
        auth(api_client, logoped)
        with django_assert_max_num_queries(8):
            api_client.get("/api/v1/caseload/")
