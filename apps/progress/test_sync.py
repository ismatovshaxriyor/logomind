"""Progress sync: access matrix, idempotency, hardening, enums."""

import uuid

import pytest
from django.utils import timezone

from apps.children.models import Child
from apps.common.factories import ChildFactory, LogopedFactory, ParentFactory, auth, grant
from apps.progress.models import Answer, Assessment, Reward, Session

pytestmark = pytest.mark.django_db

ROLES = ["owner", "editor", "reader", "stranger"]
ALLOWED = {"owner": True, "editor": True, "reader": False, "stranger": False}
SESSIONS, REWARDS, ASSESSMENTS = (
    "/api/v1/sync/sessions/",
    "/api/v1/sync/rewards/",
    "/api/v1/sync/assessments/",
)


def now():
    return timezone.now().isoformat()


def uid():
    return str(uuid.uuid4())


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


def session_row(child, *, id=None, answers=(), **extra):
    return {
        "id": id or uid(),
        "child_id": str(child.id),
        "exercise_slug": "greeting-1",
        "started_at": now(),
        "finished_at": None,
        "answers": list(answers),
        **extra,
    }


def answer_row(round_index=0, *, id=None, is_correct=True, **extra):
    return {
        "id": id or uid(),
        "round_index": round_index,
        "is_correct": is_correct,
        "response": {"picked": "a"},
        "answered_at": now(),
        **extra,
    }


def push_sessions(client, rows):
    return client.post(SESSIONS, {"sessions": rows}, format="json")


class TestUnauthenticatedAndMethods:
    @pytest.mark.parametrize("url", [SESSIONS, REWARDS, ASSESSMENTS])
    def test_401(self, api_client, url):
        assert api_client.post(url, [], format="json").status_code == 401

    @pytest.mark.parametrize("url", [SESSIONS, REWARDS, ASSESSMENTS])
    def test_there_is_no_read_endpoint(self, api_client, world, url):
        auth(api_client, world["owner"])
        assert api_client.get(url).status_code == 405


class TestAccessMatrix:
    @pytest.mark.parametrize("role", ROLES)
    def test_sessions_and_nested_answers(self, api_client, world, role):
        auth(api_client, world[role])
        row = session_row(world["child"], answers=[answer_row(0)])
        body = push_sessions(api_client, [row]).json()
        allowed = ALLOWED[role]
        assert (body["sessions"]["accepted"] == [row["id"]]) is allowed
        assert (len(body["answers"]["accepted"]) == 1) is allowed
        assert Session.objects.filter(pk=row["id"]).exists() is allowed
        assert Answer.objects.count() == (1 if allowed else 0)
        if not allowed:
            assert body["sessions"]["rejected"][0]["id"] == row["id"]
            assert len(body["answers"]["rejected"]) == 1  # answers don't sneak in

    @pytest.mark.parametrize("role", ROLES)
    def test_rewards(self, api_client, world, role):
        auth(api_client, world[role])
        row = {"id": uid(), "child_id": str(world["child"].id), "kind": "star", "awarded_at": now()}
        body = api_client.post(REWARDS, [row], format="json").json()
        assert (body["accepted"] == [row["id"]]) is ALLOWED[role]
        assert Reward.objects.filter(pk=row["id"]).exists() is ALLOWED[role]

    @pytest.mark.parametrize("role", ROLES)
    def test_assessments(self, api_client, world, role):
        auth(api_client, world[role])
        row = {
            "id": uid(),
            "child_id": str(world["child"].id),
            "starting_level": "foundation",
            "assessed_at": now(),
        }
        body = api_client.post(ASSESSMENTS, [row], format="json").json()
        assert (body["accepted"] == [row["id"]]) is ALLOWED[role]
        assert Assessment.objects.filter(pk=row["id"]).exists() is ALLOWED[role]

    @pytest.mark.parametrize("role", ROLES)
    def test_answer_pushed_for_an_existing_session(self, api_client, world, role):
        session = Session.objects.create(
            child=world["child"], exercise_slug="x", started_at=timezone.now()
        )
        auth(api_client, world[role])
        row = session_row(world["child"], id=str(session.id), answers=[answer_row(3)])
        push_sessions(api_client, [row])
        assert Answer.objects.filter(session=session, round_index=3).exists() is ALLOWED[role]

    def test_rejection_shape(self, api_client, world):
        auth(api_client, world["stranger"])
        row = session_row(world["child"])
        rejected = push_sessions(api_client, [row]).json()["sessions"]["rejected"]
        assert set(rejected[0]) == {"id", "errors"}


class TestIdempotency:
    def test_same_batch_twice_creates_no_duplicates(self, api_client, world):
        auth(api_client, world["owner"])
        child = world["child"]
        rows = [
            session_row(child, answers=[answer_row(0), answer_row(1, is_correct=False)]),
            session_row(child),
        ]
        reward = {"id": uid(), "child_id": str(child.id), "kind": "star", "awarded_at": now()}
        assessment = {
            "id": uid(),
            "child_id": str(child.id),
            "starting_level": "advanced",
            "assessed_at": now(),
        }
        for _ in range(2):
            assert push_sessions(api_client, rows).status_code == 200
            assert api_client.post(REWARDS, [reward], format="json").status_code == 200
            assert api_client.post(ASSESSMENTS, [assessment], format="json").status_code == 200
        assert Session.objects.count() == 2
        assert Answer.objects.count() == 2
        assert Reward.objects.count() == 1
        assert Assessment.objects.count() == 1

    def test_retry_updates_in_place(self, api_client, world):
        auth(api_client, world["owner"])
        row = session_row(world["child"], answers=[answer_row(0, is_correct=False)])
        push_sessions(api_client, [row])
        row["finished_at"] = now()
        row["answers"][0]["is_correct"] = True
        push_sessions(api_client, [row])
        session = Session.objects.get(pk=row["id"])
        assert session.finished_at is not None
        assert Answer.objects.get().is_correct is True

    def test_answer_key_is_session_and_round_not_id(self, api_client, world):
        auth(api_client, world["owner"])
        sid = uid()
        first = answer_row(0, is_correct=False)
        push_sessions(api_client, [session_row(world["child"], id=sid, answers=[first])])
        retry = answer_row(0, is_correct=True)  # fresh client id, same (session, round)
        assert retry["id"] != first["id"]
        resp = push_sessions(api_client, [session_row(world["child"], id=sid, answers=[retry])])
        assert resp.json()["answers"]["accepted"] == [retry["id"]]
        stored = Answer.objects.get()
        assert stored.is_correct is True
        assert str(stored.id) == first["id"]  # the original row was updated

    def test_unfinished_session_stays_unfinished(self, api_client, world):
        auth(api_client, world["owner"])
        row = session_row(world["child"])
        push_sessions(api_client, [row])
        assert Session.objects.get().finished_at is None


class TestHardening:
    def test_cannot_overwrite_another_childs_session_by_id(self, api_client):
        victim_child = ChildFactory()
        session = Session.objects.create(
            child=victim_child, exercise_slug="orig", started_at=timezone.now()
        )
        attacker = ParentFactory()
        mine = ChildFactory(owner=attacker)
        auth(api_client, attacker)
        row = session_row(mine, id=str(session.id), exercise_slug="hacked")
        body = push_sessions(api_client, [row]).json()
        assert body["sessions"]["accepted"] == []
        session.refresh_from_db()
        assert (session.exercise_slug, session.child_id) == ("orig", victim_child.id)

    def test_cannot_overwrite_another_childs_reward_by_id(self, api_client):
        victim = ChildFactory()
        reward = Reward.objects.create(child=victim, kind="star", awarded_at=timezone.now())
        attacker = ParentFactory()
        auth(api_client, attacker)
        row = {
            "id": str(reward.id),
            "child_id": str(ChildFactory(owner=attacker).id),
            "kind": "hacked",
            "awarded_at": now(),
        }
        assert api_client.post(REWARDS, [row], format="json").json()["accepted"] == []
        reward.refresh_from_db()
        assert reward.kind == "star"

    def test_cannot_overwrite_another_childs_assessment_by_id(self, api_client):
        victim = ChildFactory()
        assessment = Assessment.objects.create(
            child=victim, intake_band="foundation", assessed_at=timezone.now()
        )
        attacker = ParentFactory()
        auth(api_client, attacker)
        row = {
            "id": str(assessment.id),
            "child_id": str(ChildFactory(owner=attacker).id),
            "starting_level": "advanced",
            "assessed_at": now(),
        }
        assert api_client.post(ASSESSMENTS, [row], format="json").json()["accepted"] == []
        assessment.refresh_from_db()
        assert assessment.intake_band == "foundation"

    def test_answer_id_cannot_be_reused_for_another_round(self, api_client, world):
        auth(api_client, world["owner"])
        sid = uid()
        first = answer_row(0)
        push_sessions(api_client, [session_row(world["child"], id=sid, answers=[first])])
        clash = answer_row(1, id=first["id"])  # same id, different round -> would be a PK clash
        resp = push_sessions(api_client, [session_row(world["child"], id=sid, answers=[clash])])
        assert resp.status_code == 200
        assert resp.json()["answers"]["rejected"][0]["id"] == first["id"]
        assert Answer.objects.count() == 1

    def test_same_round_twice_in_one_batch_does_not_crash(self, api_client, world):
        auth(api_client, world["owner"])
        rows = [
            session_row(world["child"], answers=[answer_row(0, is_correct=False), answer_row(0)])
        ]
        resp = push_sessions(api_client, rows)
        assert resp.status_code == 200
        assert Answer.objects.get().is_correct is True  # last write wins

    def test_same_session_twice_in_one_batch_does_not_crash(self, api_client, world):
        auth(api_client, world["owner"])
        sid = uid()
        rows = [
            session_row(world["child"], id=sid, exercise_slug="a"),
            session_row(world["child"], id=sid, exercise_slug="b"),
        ]
        assert push_sessions(api_client, rows).status_code == 200
        assert Session.objects.get(pk=sid).exercise_slug == "b"

    def test_bad_row_does_not_sink_the_batch(self, api_client, world):
        auth(api_client, world["owner"])
        good = session_row(world["child"], answers=[answer_row(0)])
        bad = {"id": uid(), "child_id": "not-a-uuid"}
        body = push_sessions(api_client, [bad, good, "junk", None]).json()
        assert body["sessions"]["accepted"] == [good["id"]]
        assert len(body["sessions"]["rejected"]) == 3
        assert Session.objects.count() == 1 and Answer.objects.count() == 1

    def test_answers_with_a_missing_session_are_rejected(self, api_client, world):
        auth(api_client, world["owner"])
        orphan = session_row(world["child"], child_id=str(uuid.uuid4()), answers=[answer_row(0)])
        body = push_sessions(api_client, [orphan]).json()
        assert body["sessions"]["accepted"] == []
        assert body["answers"]["accepted"] == []

    @pytest.mark.parametrize(
        "bad_answer",
        [
            {"round_index": -1},
            {"round_index": "x"},
            {"is_correct": "maybe"},
            {"answered_at": "yesterday"},
        ],
    )
    def test_invalid_answer_fields_rejected(self, api_client, world, bad_answer):
        auth(api_client, world["owner"])
        row = session_row(world["child"], answers=[{**answer_row(0), **bad_answer}])
        body = push_sessions(api_client, [row]).json()
        assert body["sessions"]["accepted"] == [row["id"]]
        assert body["answers"]["accepted"] == [] and len(body["answers"]["rejected"]) == 1

    @pytest.mark.parametrize(
        ("url", "body"),
        [
            (SESSIONS, []),
            (SESSIONS, {"sessions": "x"}),
            (SESSIONS, {}),
            (REWARDS, {"a": 1}),
            (ASSESSMENTS, "x"),
        ],
    )
    def test_malformed_top_level_is_a_real_400(self, api_client, world, url, body):
        auth(api_client, world["owner"])
        assert api_client.post(url, body, format="json").status_code == 400

    def test_batch_does_not_cost_a_query_per_row(
        self, api_client, world, django_assert_max_num_queries
    ):
        auth(api_client, world["owner"])
        rows = [
            session_row(world["child"], answers=[answer_row(i) for i in range(5)])
            for _ in range(20)
        ]
        with django_assert_max_num_queries(30):
            body = push_sessions(api_client, rows).json()
        assert len(body["sessions"]["accepted"]) == 20
        assert len(body["answers"]["accepted"]) == 100


class TestRewards:
    def test_session_must_belong_to_the_child(self, api_client, world):
        other = ChildFactory(owner=world["owner"])
        session = Session.objects.create(child=other, exercise_slug="x", started_at=timezone.now())
        auth(api_client, world["owner"])
        row = {
            "id": uid(),
            "child_id": str(world["child"].id),
            "session_id": str(session.id),
            "kind": "star",
            "awarded_at": now(),
        }
        body = api_client.post(REWARDS, [row], format="json").json()
        assert body["accepted"] == []
        assert "session_id" in body["rejected"][0]["errors"]

    def test_session_is_optional(self, api_client, world):
        auth(api_client, world["owner"])
        row = {"id": uid(), "child_id": str(world["child"].id), "kind": "star", "awarded_at": now()}
        assert api_client.post(REWARDS, [row], format="json").json()["accepted"] == [row["id"]]

    def test_reward_for_session_pushed_in_the_same_sync_tick(self, api_client, world):
        auth(api_client, world["owner"])
        row = session_row(world["child"])
        push_sessions(api_client, [row])
        reward = {
            "id": uid(),
            "child_id": str(world["child"].id),
            "session_id": row["id"],
            "kind": "star",
            "awarded_at": now(),
        }
        assert api_client.post(REWARDS, [reward], format="json").json()["accepted"] == [
            reward["id"]
        ]


class TestAssessmentsEnum:
    def _push(self, client, child, level):
        row = {
            "id": uid(),
            "child_id": str(child.id),
            "starting_level": level,
            "assessed_at": now(),
        }
        return client.post(ASSESSMENTS, [row], format="json").json(), row

    @pytest.mark.parametrize("level", ["foundation", "intermediate", "advanced"])
    def test_valid_bands_accepted(self, api_client, world, level):
        auth(api_client, world["owner"])
        resp, row = self._push(api_client, world["child"], level)
        assert resp["accepted"] == [row["id"]]
        assert Assessment.objects.get().intake_band == level

    @pytest.mark.parametrize("level", ["3", 3, 1, "1", "Foundation", "beginner", "", None, True])
    def test_tier_like_and_unknown_values_are_rejected_never_coerced(
        self, api_client, world, level
    ):
        auth(api_client, world["owner"])
        resp, _ = self._push(api_client, world["child"], level)
        assert resp["accepted"] == []
        assert "starting_level" in resp["rejected"][0]["errors"]
        assert not Assessment.objects.exists()

    def test_assessed_by_is_the_pusher(self, api_client, world):
        auth(api_client, world["editor"])
        self._push(api_client, world["child"], "foundation")
        assert Assessment.objects.get().assessed_by_id == world["editor"].id

    def test_child_tier_and_intake_band_are_different_fields(self, api_client, world):
        auth(api_client, world["owner"])
        child = world["child"]
        self._push(api_client, child, "advanced")
        child.refresh_from_db()
        assert child.starting_level == 1  # untouched by an assessment
        assert Child.objects.get(pk=child.pk).starting_level == 1
