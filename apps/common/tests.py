import io
import logging

import pytest
from django.conf import settings
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.common.factories import ParentFactory, auth
from apps.common.privacy import RedactingFormatter, mask_phone, redact

pytestmark = pytest.mark.django_db


class TestHealth:
    def test_health_is_public(self, api_client):
        for url in ("/api/v1/health/", "/health/"):
            resp = api_client.get(url)
            assert resp.status_code == 200
            assert resp.json()["status"] == "ok"


class TestPagination:
    def test_page_size_is_20_and_not_client_controlled(self, api_client):
        from apps.content.models import ContentPack, Exercise

        pack = ContentPack.objects.create(version="1", is_current=True)
        for i in range(25):
            Exercise.objects.create(pack=pack, slug=f"ex-{i:02d}", document={})
        auth(api_client, ParentFactory())
        first = api_client.get("/api/v1/content/exercises/?page_size=100").json()
        assert first["count"] == 25
        assert len(first["results"]) == 20
        assert first["next"] and first["previous"] is None
        second = api_client.get("/api/v1/content/exercises/?page=2").json()
        assert len(second["results"]) == 5


class TestUzbekErrors:
    def test_missing_credentials(self):
        resp = APIClient().get("/api/v1/auth/me/")
        assert resp.status_code == 401
        assert resp.json() == {"detail": "Autentifikatsiya ma'lumotlari taqdim etilmagan."}

    def test_invalid_token(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer nonsense")
        resp = client.get("/api/v1/auth/me/")
        assert resp.status_code == 401
        assert resp.json() == {"detail": "Token yaroqsiz yoki muddati o'tgan."}

    def test_not_found(self, api_client):
        auth(api_client, ParentFactory())
        resp = api_client.get("/api/v1/content/packs/current/")
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Joriy kontent paketi topilmadi."}

    def test_required_field(self, api_client):
        resp = api_client.post("/api/v1/auth/login/", {}, format="json")
        assert resp.status_code == 400
        assert resp.json()["email"] == ["Bu maydon majburiy."]

    def test_malformed_json(self, api_client):
        resp = api_client.post(
            "/api/v1/auth/login/", data="{not json", content_type="application/json"
        )
        assert resp.status_code == 400
        assert resp.json() == {"detail": "So'rov tanasi noto'g'ri shaklda."}

    def test_throttled_message(self, api_client):
        for _ in range(10):
            api_client.post("/api/v1/auth/login/", {"email": "a@b.uz", "password": "x"})
        resp = api_client.post("/api/v1/auth/login/", {"email": "a@b.uz", "password": "x"})
        assert resp.status_code == 429
        assert "So'rovlar juda ko'p" in resp.json()["detail"]


class TestRedaction:
    def test_mask_phone(self):
        assert mask_phone("+998901234567") == "+99890***4567"

    def test_redact_finds_phones_in_free_text(self):
        text = "IntegrityError: Key (phone)=(+998901234567) already exists; sms to 998901234567"
        out = redact(text)
        assert "1234567" not in out
        assert out.count("***4567") == 2

    def test_formatter_masks_traceback_too(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(RedactingFormatter("%(message)s"))
        logger = logging.getLogger("redaction-test")
        logger.propagate = False
        logger.addHandler(handler)
        try:
            raise ValueError("duplicate phone +998901234567")
        except ValueError:
            logger.exception("failed for +998901234567")
        output = stream.getvalue()
        assert "+998901234567" not in output
        assert "+99890***4567" in output

    def test_project_logging_uses_the_redacting_formatter(self):
        formatter = settings.LOGGING["formatters"]["redacted"]["()"]
        assert formatter == "apps.common.privacy.RedactingFormatter"
        assert settings.LOGGING["handlers"]["console"]["formatter"] == "redacted"


@override_settings(DEBUG=False)
def test_no_media_root_configured():
    assert not getattr(settings, "MEDIA_ROOT", "")


class TestSeedDemo:
    def test_refuses_to_run_outside_debug(self, settings):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        settings.DEBUG = False
        with pytest.raises(CommandError, match="DEBUG"):
            call_command("seed_demo")
        assert not User.objects.exists()

    def test_runs_in_debug_and_is_repeatable(self, settings):
        from django.core.management import call_command

        settings.DEBUG = True
        call_command("seed_demo", stdout=io.StringIO())
        call_command("seed_demo", stdout=io.StringIO())
        assert User.objects.filter(role="parent").count() == 1
