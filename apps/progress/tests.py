import uuid

import pytest
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Role, User
from apps.children.models import Child, ChildAccess

from .models import Answer, Assessment, Reward, Session

pytestmark = pytest.mark.django_db


def _auth(api_client, user):
    access = RefreshToken.for_user(user).access_token
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")


def _parent():
    return User.objects.create_user(
        role=Role.PARENT, phone=f"+99890{uuid.uuid4().int % 10_000_000:07d}"
    )


def _child(owner):
    return Child.objects.create(owner=owner, full_name="Test bola", starting_level=1)


def _now():
    return timezone.now().isoformat()


class TestSessionsPush:
    def test_session_with_nested_answers(self, api_client):
        parent = _parent()
        child = _child(parent)
        _auth(api_client, parent)

        session_id = str(uuid.uuid4())
        answer_id = str(uuid.uuid4())

        resp = api_client.post(
            "/api/v1/sync/sessions/",
            {
                "sessions": [
                    {
                        "id": session_id,
                        "child_id": str(child.id),
                        "exercise_slug": "ex-1",
                        "started_at": _now(),
                        "answers": [
                            {
                                "id": answer_id,
                                "round_index": 0,
                                "is_correct": True,
                                "response": {"picked": "a"},
                                "answered_at": _now(),
                            }
                        ],
                    }
                ]
            },
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["sessions"]["accepted"] == [session_id]
        assert resp.data["answers"]["accepted"] == [answer_id]
        assert Session.objects.filter(pk=session_id).exists()
        assert Answer.objects.get(pk=answer_id).is_correct is True

    def test_retry_is_idempotent_on_session_round(self, api_client):
        parent = _parent()
        child = _child(parent)
        _auth(api_client, parent)

        session_id = str(uuid.uuid4())
        body = {
            "sessions": [
                {
                    "id": session_id,
                    "child_id": str(child.id),
                    "exercise_slug": "ex-1",
                    "started_at": _now(),
                    "answers": [
                        {
                            "id": str(uuid.uuid4()),
                            "round_index": 0,
                            "is_correct": False,
                            "answered_at": _now(),
                        }
                    ],
                }
            ]
        }
        api_client.post("/api/v1/sync/sessions/", body, format="json")

        # Retry with a DIFFERENT client id for the same (session, round_index) —
        # simulates a retried push after a crash before the ack was recorded.
        body["sessions"][0]["answers"][0]["id"] = str(uuid.uuid4())
        body["sessions"][0]["answers"][0]["is_correct"] = True
        resp = api_client.post("/api/v1/sync/sessions/", body, format="json")

        assert resp.status_code == 200
        assert Answer.objects.filter(session_id=session_id).count() == 1
        assert Answer.objects.get(session_id=session_id, round_index=0).is_correct is True

    def test_answer_rejected_for_unwritable_child(self, api_client):
        owner = _parent()
        child = _child(owner)
        stranger = _parent()
        _auth(api_client, stranger)

        session_id = str(uuid.uuid4())
        resp = api_client.post(
            "/api/v1/sync/sessions/",
            {
                "sessions": [
                    {
                        "id": session_id,
                        "child_id": str(child.id),
                        "exercise_slug": "ex-1",
                        "started_at": _now(),
                        "answers": [],
                    }
                ]
            },
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["sessions"]["accepted"] == []
        assert not Session.objects.filter(pk=session_id).exists()

    def test_therapist_with_edit_grant_can_push(self, api_client):
        owner = _parent()
        child = _child(owner)
        logoped = User.objects.create_user(
            role=Role.LOGOPED, email="t@example.com", password="test-pass-12345"
        )
        ChildAccess.objects.create(child=child, grantee=logoped, can_edit=True)
        _auth(api_client, logoped)

        session_id = str(uuid.uuid4())
        resp = api_client.post(
            "/api/v1/sync/sessions/",
            {
                "sessions": [
                    {
                        "id": session_id,
                        "child_id": str(child.id),
                        "exercise_slug": "ex-1",
                        "started_at": _now(),
                        "answers": [],
                    }
                ]
            },
            format="json",
        )
        assert resp.data["sessions"]["accepted"] == [session_id]

    def test_finished_at_null_never_backfilled_stays_null_until_pushed(self, api_client):
        parent = _parent()
        child = _child(parent)
        _auth(api_client, parent)

        session_id = str(uuid.uuid4())
        api_client.post(
            "/api/v1/sync/sessions/",
            {
                "sessions": [
                    {
                        "id": session_id,
                        "child_id": str(child.id),
                        "exercise_slug": "ex-1",
                        "started_at": _now(),
                        "answers": [],
                    }
                ]
            },
            format="json",
        )
        session = Session.objects.get(pk=session_id)
        assert session.finished_at is None


class TestRewardsPush:
    def test_mixed_batch_partial_accept(self, api_client):
        parent = _parent()
        child = _child(parent)
        _auth(api_client, parent)

        good_id = str(uuid.uuid4())
        resp = api_client.post(
            "/api/v1/sync/rewards/",
            [
                {
                    "id": good_id,
                    "child_id": str(child.id),
                    "kind": "star",
                    "awarded_at": _now(),
                },
                {
                    "id": str(uuid.uuid4()),
                    "child_id": str(uuid.uuid4()),  # not this user's child
                    "kind": "star",
                    "awarded_at": _now(),
                },
            ],
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["accepted"] == [good_id]
        assert len(resp.data["rejected"]) == 1
        assert Reward.objects.count() == 1


class TestAssessmentsPushDefect1:
    """docs/contract/backend-map.md "defect 1" — starting_level means two different
    things on Child vs Assessment. A tier value must never silently land in
    an assessment's intake_band."""

    def test_valid_intake_band_accepted(self, api_client):
        parent = _parent()
        child = _child(parent)
        _auth(api_client, parent)

        resp = api_client.post(
            "/api/v1/sync/assessments/",
            [
                {
                    "id": str(uuid.uuid4()),
                    "child_id": str(child.id),
                    "starting_level": "foundation",
                    "assessed_at": _now(),
                }
            ],
            format="json",
        )
        assert resp.status_code == 200
        assert len(resp.data["accepted"]) == 1
        assert Assessment.objects.get().intake_band == "foundation"

    def test_tier_like_value_rejected(self, api_client):
        parent = _parent()
        child = _child(parent)
        _auth(api_client, parent)

        resp = api_client.post(
            "/api/v1/sync/assessments/",
            [
                {
                    "id": str(uuid.uuid4()),
                    "child_id": str(child.id),
                    "starting_level": "3",
                    "assessed_at": _now(),
                }
            ],
            format="json",
        )
        assert resp.status_code == 200  # batch itself never hard-fails
        assert resp.data["accepted"] == []
        assert len(resp.data["rejected"]) == 1
        assert Assessment.objects.count() == 0
