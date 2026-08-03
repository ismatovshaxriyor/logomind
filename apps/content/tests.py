import uuid

import pytest
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Role, User

from .models import ContentPack, Exercise

pytestmark = pytest.mark.django_db


def _auth(api_client, user):
    access = RefreshToken.for_user(user).access_token
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")


def _user():
    return User.objects.create_user(
        role=Role.PARENT, phone=f"+99890{uuid.uuid4().int % 10_000_000:07d}"
    )


class TestContentPack:
    def test_current_pack_returned(self, api_client):
        ContentPack.objects.create(version="1.0.0", channel="stable", is_current=False)
        current = ContentPack.objects.create(version="1.1.0", channel="stable", is_current=True)

        _auth(api_client, _user())
        resp = api_client.get("/api/v1/content/packs/current/")
        assert resp.status_code == 200
        assert resp.data["version"] == "1.1.0" == current.version

    def test_setting_current_demotes_previous(self):
        first = ContentPack.objects.create(version="1.0.0", channel="stable", is_current=True)
        ContentPack.objects.create(version="1.1.0", channel="stable", is_current=True)

        first.refresh_from_db()
        assert first.is_current is False

    def test_no_current_pack_404(self, api_client):
        _auth(api_client, _user())
        resp = api_client.get("/api/v1/content/packs/current/")
        assert resp.status_code == 404


class TestExercises:
    def test_document_change_does_not_need_new_row_id(self):
        pack = ContentPack.objects.create(version="1.0.0", channel="stable")
        ex = Exercise.objects.create(
            pack=pack,
            slug="greeting-1",
            document={"module_code": "greetings", "level": 1, "diagnoses": ["apraxia"]},
        )
        assert ex.module_code == "greetings"
        assert ex.level == 1
        assert ex.diagnoses == ["apraxia"]

        ex.document = {"module_code": "greetings", "level": 2, "diagnoses": ["apraxia", "asd"]}
        ex.save()
        ex.refresh_from_db()
        assert ex.level == 2
        assert ex.diagnoses == ["apraxia", "asd"]

    def test_list_filters_by_pack(self, api_client):
        pack_a = ContentPack.objects.create(version="1.0.0", channel="stable")
        pack_b = ContentPack.objects.create(version="2.0.0", channel="stable")
        Exercise.objects.create(pack=pack_a, slug="a-1", document={"module_code": "m"})
        Exercise.objects.create(pack=pack_b, slug="b-1", document={"module_code": "m"})

        _auth(api_client, _user())
        resp = api_client.get(f"/api/v1/content/exercises/?pack={pack_a.id}")
        assert resp.status_code == 200
        slugs = [row["slug"] for row in resp.data["results"]]
        assert slugs == ["a-1"]
