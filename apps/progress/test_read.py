"""B1: a child's results, read by owner / therapists."""

import uuid
from datetime import UTC, datetime

import pytest

from apps.common.factories import ChildFactory, LogopedFactory, ParentFactory, auth, grant
from apps.content.models import ContentPack, Exercise
from apps.progress.models import Answer, Assessment, Reward, Session

pytestmark = pytest.mark.django_db

ROLES = ["owner", "editor", "reader", "stranger"]
READABLE = {"owner": True, "editor": True, "reader": True, "stranger": False}


def dt(day, hour=10, minute=0, month=8):
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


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


def url(child, what):
    return f"/api/v1/children/{child.id}/{what}/"


def make_session(child, slug="cog_home_l1", started=None, finished=None, answers=()):
    started = started or dt(1)
    session = Session.objects.create(
        child=child, exercise_slug=slug, started_at=started, finished_at=finished
    )
    for i, (ok, response) in enumerate(answers):
        Answer.objects.create(
            session=session, round_index=i, is_correct=ok, response=response, answered_at=started
        )
    return session


class TestAccess:
    @pytest.mark.parametrize("what", ["sessions", "rewards", "assessments", "summary"])
    def test_401(self, api_client, world, what):
        assert api_client.get(url(world["child"], what)).status_code == 401

    @pytest.mark.parametrize("what", ["sessions", "rewards", "assessments", "summary"])
    @pytest.mark.parametrize("role", ROLES)
    def test_matrix(self, api_client, world, what, role):
        auth(api_client, world[role])
        status = api_client.get(url(world["child"], what)).status_code
        assert status == (200 if READABLE[role] else 404)

    @pytest.mark.parametrize("what", ["sessions", "rewards", "assessments", "summary"])
    def test_unknown_child_is_the_same_404(self, api_client, world, what):
        auth(api_client, world["owner"])
        assert api_client.get(f"/api/v1/children/{uuid.uuid4()}/{what}/").status_code == 404

    def test_revoked_grant_loses_access_at_once(self, api_client, world):
        auth(api_client, world["reader"])
        assert api_client.get(url(world["child"], "sessions")).status_code == 200
        world["child"].access_grants.filter(grantee=world["reader"]).delete()
        assert api_client.get(url(world["child"], "sessions")).status_code == 404

    @pytest.mark.parametrize("what", ["sessions", "rewards", "assessments", "summary"])
    def test_read_only(self, api_client, world, what):
        auth(api_client, world["owner"])
        for method in ("post", "put", "patch", "delete"):
            assert getattr(api_client, method)(url(world["child"], what)).status_code == 405

    def test_never_leaks_another_childs_rows(self, api_client, world):
        make_session(ChildFactory(), answers=[(True, {})])
        mine = make_session(world["child"])
        auth(api_client, world["owner"])
        ids = [r["id"] for r in api_client.get(url(world["child"], "sessions")).json()["results"]]
        assert ids == [str(mine.id)]


class TestSessions:
    def test_shape_matches_the_contract_and_includes_unfinished(self, api_client, world):
        done = make_session(
            world["child"],
            finished=dt(1, 10, 4),
            answers=[(True, {"response_ms": 900, "attempts": 1, "prompt_repeats": 0})],
        )
        open_ = make_session(world["child"], started=dt(2))
        auth(api_client, world["owner"])
        body = api_client.get(url(world["child"], "sessions")).json()
        assert body["count"] == 2 and body["next"] is None
        first, second = body["results"]  # newest first
        assert first["id"] == str(open_.id) and first["finished_at"] is None
        assert first["answers"] == []
        assert set(second) == {
            "id",
            "child_id",
            "exercise_slug",
            "started_at",
            "finished_at",
            "answers",
        }
        assert second["child_id"] == str(world["child"].id)
        assert second["answers"] == [
            {
                "round_index": 0,
                "is_correct": True,
                "answered_at": "2026-08-01T10:00:00Z",
                "response": {"response_ms": 900, "attempts": 1, "prompt_repeats": 0},
            }
        ]
        assert second["id"] == str(done.id)

    def test_answers_ordered_by_round(self, api_client, world):
        make_session(world["child"], answers=[(True, {}), (False, {}), (True, {})])
        auth(api_client, world["owner"])
        rounds = [
            a["round_index"]
            for a in api_client.get(url(world["child"], "sessions")).json()["results"][0]["answers"]
        ]
        assert rounds == [0, 1, 2]

    def test_date_range_is_inclusive_on_both_ends(self, api_client, world):
        for day in (1, 2, 3, 4):
            make_session(world["child"], started=dt(day, 12))
        auth(api_client, world["owner"])

        def days(**q):
            rows = api_client.get(url(world["child"], "sessions"), q).json()["results"]
            return sorted(r["started_at"][8:10] for r in rows)

        assert days(**{"from": "2026-08-02", "to": "2026-08-03"}) == ["02", "03"]
        assert days(**{"from": "2026-08-03"}) == ["03", "04"]
        assert days(to="2026-08-01") == ["01"]
        assert days(**{"from": "2026-08-02", "to": "2026-08-02"}) == ["02"]

    def test_dates_are_read_in_tashkent_time(self, api_client, world):
        # 2026-08-01 20:00Z is 2026-08-02 01:00 in Tashkent (UTC+5).
        make_session(world["child"], started=dt(1, 20))
        auth(api_client, world["owner"])
        get = lambda day: api_client.get(  # noqa: E731
            url(world["child"], "sessions"), {"from": day, "to": day}
        ).json()["count"]
        assert get("2026-08-02") == 1 and get("2026-08-01") == 0

    def test_exercise_slug_filter(self, api_client, world):
        make_session(world["child"], slug="a")
        make_session(world["child"], slug="b", started=dt(2))
        auth(api_client, world["owner"])
        body = api_client.get(url(world["child"], "sessions"), {"exercise_slug": "b"}).json()
        assert [r["exercise_slug"] for r in body["results"]] == ["b"]

    @pytest.mark.parametrize(
        "query",
        [{"from": "yesterday"}, {"to": "2026-13-01"}, {"from": "2026-08-05", "to": "2026-08-01"}],
    )
    def test_bad_dates_are_400(self, api_client, world, query):
        auth(api_client, world["owner"])
        assert api_client.get(url(world["child"], "sessions"), query).status_code == 400

    def test_paginated_and_no_n_plus_one(self, api_client, world, django_assert_max_num_queries):
        for i in range(25):
            make_session(world["child"], started=dt(1, 8, i), answers=[(True, {})] * 3)
        auth(api_client, world["owner"])
        with django_assert_max_num_queries(8):
            body = api_client.get(url(world["child"], "sessions")).json()
        assert body["count"] == 25 and len(body["results"]) == 20 and body["next"]
        assert (
            len(api_client.get(url(world["child"], "sessions"), {"page": 2}).json()["results"]) == 5
        )


class TestRewardsAndAssessments:
    def test_rewards(self, api_client, world):
        session = make_session(world["child"])
        Reward.objects.create(child=world["child"], session=session, kind="star", awarded_at=dt(1))
        Reward.objects.create(child=world["child"], kind="medal", awarded_at=dt(3))
        auth(api_client, world["reader"])
        body = api_client.get(url(world["child"], "rewards")).json()
        assert [r["kind"] for r in body["results"]] == ["medal", "star"]
        assert set(body["results"][0]) == {"id", "child_id", "session_id", "kind", "awarded_at"}
        assert body["results"][0]["session_id"] is None
        assert body["results"][1]["session_id"] == str(session.id)
        ranged = api_client.get(url(world["child"], "rewards"), {"from": "2026-08-02"}).json()
        assert ranged["count"] == 1

    def test_assessments_use_the_wire_name_starting_level(self, api_client, world):
        Assessment.objects.create(child=world["child"], intake_band="advanced", assessed_at=dt(1))
        auth(api_client, world["editor"])
        row = api_client.get(url(world["child"], "assessments")).json()["results"][0]
        assert set(row) == {"id", "child_id", "starting_level", "assessed_at"}
        assert row["starting_level"] == "advanced"


@pytest.fixture
def catalogue():
    pack = ContentPack.objects.create(version="1", is_current=True)
    for slug, module in (("cog_a", "cognitive"), ("sp_a", "speech")):
        Exercise.objects.create(pack=pack, slug=slug, document={"module_code": module, "level": 1})


def rounds(n, ok=True, ms=1000, attempts=1):
    return [(ok, {"response_ms": ms, "attempts": attempts})] * n


class TestSummary:
    def test_empty(self, api_client, world):
        auth(api_client, world["owner"])
        assert api_client.get(url(world["child"], "summary")).json() == {
            "exercises_completed": 0,
            "days_practised": 0,
            "active_seconds": 0,
            "first_try_rate": None,
            "median_response_ms": None,
            "by_module": [],
        }

    def test_totals(self, api_client, world, catalogue):
        c = world["child"]
        make_session(c, "cog_a", dt(1, 10), dt(1, 10, 5), rounds(4, ms=900))  # 300 s
        make_session(
            c, "cog_a", dt(1, 15), dt(1, 15, 1), rounds(2, ms=2000, attempts=2)
        )  # same day
        make_session(
            c, "sp_a", dt(3, 10), None, [(False, {"response_ms": 3000, "attempts": 1})]
        )  # abandoned
        auth(api_client, world["owner"])
        body = api_client.get(url(c, "summary")).json()
        assert body["exercises_completed"] == 2  # the unfinished one is not completed
        assert body["days_practised"] == 2  # but the child did show up that day
        assert body["active_seconds"] == 300 + 60
        # 7 rounds: 4 correct at first try; the 2 correct ones took 2 attempts; 1 wrong.
        assert body["first_try_rate"] == round(4 / 7, 2)
        assert body["median_response_ms"] == 900  # sorted: 900x4, 2000x2, 3000 -> 4th of 7

    def test_median_is_the_middle_value(self, api_client, world, catalogue):
        c = world["child"]
        answers = [(True, {"response_ms": ms, "attempts": 1}) for ms in (100, 200, 300, 400, 5000)]
        make_session(c, "cog_a", answers=answers)
        auth(api_client, world["owner"])
        assert api_client.get(url(c, "summary")).json()["median_response_ms"] == 300

    @pytest.mark.parametrize(
        "response",
        [
            {},
            {"response_ms": "fast"},
            {"response_ms": -5},
            {"response_ms": True},
            {"response_ms": None},
        ],
    )
    def test_garbage_response_times_are_ignored_not_fatal(self, api_client, world, response):
        make_session(world["child"], answers=[(True, response)])
        auth(api_client, world["owner"])
        body = api_client.get(url(world["child"], "summary")).json()
        assert body["median_response_ms"] is None and body["first_try_rate"] == 1.0

    def test_a_module_needs_five_scored_rounds(self, api_client, world, catalogue):
        c = world["child"]
        make_session(c, "cog_a", dt(1), dt(1, 10, 3), rounds(5, ms=800))
        make_session(c, "sp_a", dt(2), dt(2, 10, 3), rounds(4, ms=800))  # one short
        auth(api_client, world["owner"])
        by_module = api_client.get(url(c, "summary")).json()["by_module"]
        assert by_module == [
            {
                "module_code": "cognitive",
                "exercises": 1,
                "rounds": 5,
                "first_try_rate": 1.0,
                "median_response_ms": 800,
            }
        ]

    def test_rounds_from_several_sessions_add_up_to_earn_a_row(self, api_client, world, catalogue):
        c = world["child"]
        make_session(c, "sp_a", dt(1), dt(1, 10, 3), rounds(3))
        make_session(c, "sp_a", dt(2), dt(2, 10, 3), rounds(3))
        auth(api_client, world["owner"])
        row = api_client.get(url(c, "summary")).json()["by_module"][0]
        assert (row["module_code"], row["exercises"], row["rounds"]) == ("speech", 2, 6)

    def test_unknown_exercise_counts_in_totals_but_has_no_module_row(self, api_client, world):
        make_session(world["child"], "not-in-catalogue", dt(1), dt(1, 10, 3), rounds(6))
        auth(api_client, world["owner"])
        body = api_client.get(url(world["child"], "summary")).json()
        assert body["exercises_completed"] == 1 and body["by_module"] == []

    def test_range_limits_the_aggregate(self, api_client, world):
        make_session(world["child"], started=dt(1), finished=dt(1, 10, 1))
        make_session(world["child"], started=dt(10), finished=dt(10, 10, 1))
        auth(api_client, world["owner"])
        body = api_client.get(url(world["child"], "summary"), {"from": "2026-08-05"}).json()
        assert body["exercises_completed"] == 1

    @pytest.mark.parametrize("role", ["editor", "reader"])
    def test_therapists_can_read_it(self, api_client, world, role):
        auth(api_client, world[role])
        assert api_client.get(url(world["child"], "summary")).status_code == 200

    def test_no_trend_without_a_full_range(self, api_client, world):
        auth(api_client, world["owner"])
        assert (
            "trend"
            not in api_client.get(url(world["child"], "summary"), {"from": "2026-08-01"}).json()
        )

    def test_trend_needs_enough_data_in_both_periods(self, api_client, world, catalogue):
        c = world["child"]
        make_session(c, "cog_a", dt(10), dt(10, 10, 1), rounds(5))  # current only
        auth(api_client, world["owner"])
        body = api_client.get(url(c, "summary"), {"from": "2026-08-08", "to": "2026-08-14"}).json()
        assert body["trend"] == {"first_try_rate": None, "median_response_ms": None}

    @pytest.mark.parametrize(
        ("prev_ms", "cur_ms", "expected"),
        [(1000, 1100, "flat"), (1000, 1101, "up"), (1000, 899, "down"), (1000, 900, "flat")],
    )
    def test_trend_moves_only_beyond_ten_percent(
        self, api_client, world, prev_ms, cur_ms, expected
    ):
        c = world["child"]
        make_session(
            c, started=dt(3), finished=dt(3, 10, 1), answers=rounds(5, ms=prev_ms)
        )  # previous week
        make_session(c, started=dt(10), finished=dt(10, 10, 1), answers=rounds(5, ms=cur_ms))
        auth(api_client, world["owner"])
        body = api_client.get(url(c, "summary"), {"from": "2026-08-08", "to": "2026-08-14"}).json()
        assert body["trend"]["median_response_ms"] == expected
        assert body["trend"]["first_try_rate"] == "flat"

    def test_trend_first_try_rate_drop(self, api_client, world):
        c = world["child"]
        make_session(c, started=dt(3), finished=dt(3, 10, 1), answers=rounds(10, ok=True))
        make_session(
            c,
            started=dt(10),
            finished=dt(10, 10, 1),
            answers=rounds(5, ok=True) + rounds(5, ok=False),
        )
        auth(api_client, world["owner"])
        body = api_client.get(url(c, "summary"), {"from": "2026-08-08", "to": "2026-08-14"}).json()
        assert body["trend"]["first_try_rate"] == "down"

    def test_query_count_does_not_grow_with_data(
        self, api_client, world, catalogue, django_assert_max_num_queries
    ):
        for i in range(30):
            make_session(world["child"], "cog_a", dt(1, 8, i), dt(1, 9, i), rounds(5))
        auth(api_client, world["owner"])
        with django_assert_max_num_queries(8):
            api_client.get(
                url(world["child"], "summary"), {"from": "2026-07-01", "to": "2026-08-31"}
            )
