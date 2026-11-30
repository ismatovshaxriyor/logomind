"""SMS backends (Eskiz with a faked HTTP layer), admin lockdown, purge, log privacy."""

import io
import logging

import pytest
import requests
from django.contrib import admin
from django.core.management import call_command
from django.utils import timezone

from apps.accounts import sms
from apps.accounts.admin import UserAdmin
from apps.accounts.models import OtpCode, User
from apps.accounts.sms import ConsoleSmsBackend, EskizSmsBackend, SmsDeliveryError
from apps.children.models import ChildInvite
from apps.common.factories import ChildFactory, LogopedFactory, ParentFactory, auth
from apps.common.privacy import RedactingFormatter

pytestmark = pytest.mark.django_db

PHONE = "+998901234567"


class FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


class FakeEskiz:
    """Records calls; ``script`` maps (method, path) -> list of responses."""

    def __init__(self, script):
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = []

    def __call__(self, method, url, **kwargs):
        path = url.split("/api", 1)[1]
        self.calls.append((method, path, kwargs))
        queue = self.script.get((method, path))
        assert queue, f"unexpected call {method} {path}"
        return queue.pop(0) if len(queue) > 1 else queue[0]


TOKEN_OK = FakeResponse(200, {"data": {"token": "tok-1"}})


@pytest.fixture
def eskiz_settings(settings):
    settings.SMS_BACKEND = "apps.accounts.sms.EskizSmsBackend"
    settings.ESKIZ_EMAIL = "sender@example.com"
    settings.ESKIZ_PASSWORD = "eskiz-secret"
    settings.ESKIZ_SENDER = "4546"
    settings.ESKIZ_BASE_URL = "https://notify.eskiz.uz/api"


class TestEskizBackend:
    def test_login_then_send_then_token_is_reused(self, eskiz_settings, monkeypatch):
        fake = FakeEskiz(
            {("POST", "/auth/login"): [TOKEN_OK], ("POST", "/message/sms/send"): [FakeResponse()]}
        )
        monkeypatch.setattr(sms.requests, "request", fake)

        sms.send_otp(PHONE, "123456")
        sms.send_otp(PHONE, "654321")

        assert [c[:2] for c in fake.calls] == [
            ("POST", "/auth/login"),
            ("POST", "/message/sms/send"),
            ("POST", "/message/sms/send"),  # cached token: no second login
        ]
        _, _, kwargs = fake.calls[1]
        assert kwargs["headers"] == {"Authorization": "Bearer tok-1"}
        assert kwargs["data"]["mobile_phone"] == "998901234567"  # no "+"
        assert kwargs["data"]["from"] == "4546"
        assert "123456" in kwargs["data"]["message"]
        assert kwargs["timeout"] == 10

    def test_expired_token_is_refreshed_and_send_retried(self, eskiz_settings, monkeypatch):
        fake = FakeEskiz(
            {
                ("POST", "/auth/login"): [TOKEN_OK],
                ("PATCH", "/auth/refresh"): [FakeResponse(200, {"data": {"token": "tok-2"}})],
                ("POST", "/message/sms/send"): [FakeResponse(401), FakeResponse(200)],
            }
        )
        monkeypatch.setattr(sms.requests, "request", fake)
        sms.send_otp(PHONE, "123456")
        steps = [c[:2] for c in fake.calls]
        assert steps == [
            ("POST", "/auth/login"),
            ("POST", "/message/sms/send"),
            ("PATCH", "/auth/refresh"),
            ("POST", "/message/sms/send"),
        ]
        assert fake.calls[-1][2]["headers"]["Authorization"] == "Bearer tok-2"

    def test_refresh_failure_falls_back_to_login(self, eskiz_settings, monkeypatch):
        fake = FakeEskiz(
            {
                ("POST", "/auth/login"): [
                    TOKEN_OK,
                    FakeResponse(200, {"data": {"token": "tok-3"}}),
                ],
                ("PATCH", "/auth/refresh"): [FakeResponse(401)],
                ("POST", "/message/sms/send"): [FakeResponse(401), FakeResponse(200)],
            }
        )
        monkeypatch.setattr(sms.requests, "request", fake)
        sms.send_otp(PHONE, "123456")
        assert fake.calls[-1][2]["headers"]["Authorization"] == "Bearer tok-3"

    def test_send_failure_raises_without_leaking_phone_or_code(
        self, eskiz_settings, monkeypatch, caplog
    ):
        fake = FakeEskiz(
            {
                ("POST", "/auth/login"): [TOKEN_OK],
                ("POST", "/message/sms/send"): [FakeResponse(500)],
            }
        )
        monkeypatch.setattr(sms.requests, "request", fake)
        with caplog.at_level(logging.DEBUG), pytest.raises(SmsDeliveryError) as exc:
            sms.send_otp(PHONE, "123456")
        everything = caplog.text + str(exc.value)
        assert PHONE not in everything and "123456" not in everything
        assert "+99890***4567" in caplog.text

    def test_network_error_becomes_delivery_error(self, eskiz_settings, monkeypatch):
        def explode(*a, **kw):
            raise requests.ConnectionError(f"cannot reach host for {PHONE}")

        monkeypatch.setattr(sms.requests, "request", explode)
        with pytest.raises(SmsDeliveryError) as exc:
            sms.send_otp(PHONE, "123456")
        assert PHONE not in str(exc.value)
        assert exc.value.__cause__ is None  # request exceptions can embed the body

    def test_missing_credentials(self, eskiz_settings, settings):
        settings.ESKIZ_EMAIL = ""
        with pytest.raises(SmsDeliveryError):
            EskizSmsBackend().deliver(PHONE, "x")

    def test_api_returns_503_when_eskiz_is_down(self, api_client, eskiz_settings, monkeypatch):
        fake = FakeEskiz({("POST", "/auth/login"): [FakeResponse(500)]})
        monkeypatch.setattr(sms.requests, "request", fake)
        resp = api_client.post("/api/v1/auth/otp/request/", {"phone": PHONE})
        assert resp.status_code == 503
        assert not OtpCode.objects.exists()


class TestConsoleBackend:
    def test_prints_the_code_in_debug(self, settings, capsys):
        settings.DEBUG = True
        ConsoleSmsBackend().send_otp(PHONE, "123456")
        assert "123456" in capsys.readouterr().out

    def test_outside_debug_never_prints_the_code(self, settings, capsys, caplog):
        settings.DEBUG = False
        with caplog.at_level(logging.DEBUG):
            ConsoleSmsBackend().send_otp(PHONE, "123456")
        assert "123456" not in capsys.readouterr().out + caplog.text
        assert PHONE not in caplog.text


class TestAdminLockdown:
    def test_only_user_and_content_are_registered(self):
        registered = {model._meta.label for model in admin.site._registry}
        assert registered == {"accounts.User", "content.ContentPack", "content.Exercise"}

    def test_user_admin_is_read_only_except_blocking(self, rf):
        ma = UserAdmin(User, admin.site)
        editable = set(ma.fields) - set(ma.readonly_fields)
        assert editable == {"is_active"}
        request = rf.get("/")
        assert not ma.has_add_permission(request)
        assert not ma.has_delete_permission(request)
        assert "delete_selected" not in ma.get_actions(request)

    def test_block_action_blocks_but_not_yourself(self, rf):
        staff = User.objects.create_superuser(email="root@example.com", password="x" * 12)
        victim = ParentFactory()
        request = rf.get("/")
        request.user = staff
        UserAdmin(User, admin.site).block_users(request, User.objects.all())
        victim.refresh_from_db()
        staff.refresh_from_db()
        assert victim.is_active is False
        assert staff.is_active is True

    def test_admin_pages_for_children_do_not_exist(self, client):
        staff = User.objects.create_superuser(email="root@example.com", password="x" * 12)
        client.force_login(staff)
        for url in (
            "/admin/children/child/",
            "/admin/progress/session/",
            "/admin/clinical/sessionnote/",
            "/admin/token_blacklist/outstandingtoken/",
        ):
            assert client.get(url).status_code == 404, url
        assert client.get("/admin/accounts/user/").status_code == 200
        assert client.get("/admin/content/exercise/").status_code == 200


class TestPurgeExpired:
    def test_removes_only_expired_rows(self):
        now = timezone.now()
        past, future = now - timezone.timedelta(minutes=1), now + timezone.timedelta(minutes=5)
        OtpCode.objects.create(phone="+998900000011", code_hash="a", expires_at=past)
        OtpCode.objects.create(phone="+998900000012", code_hash="b", expires_at=future)
        child = ChildFactory()
        ChildInvite.objects.create(
            child=child, created_by=child.owner, code_hash="1", expires_at=past
        )
        ChildInvite.objects.create(
            child=child, created_by=child.owner, code_hash="2", expires_at=future
        )
        call_command("purge_expired", stdout=io.StringIO())
        assert list(OtpCode.objects.values_list("phone", flat=True)) == ["+998900000012"]
        assert list(ChildInvite.objects.values_list("code_hash", flat=True)) == ["2"]

    def test_is_idempotent(self):
        call_command("purge_expired", stdout=io.StringIO())
        call_command("purge_expired", stdout=io.StringIO())

    def test_redeemed_grant_survives_invite_purge(self):
        from apps.common.factories import grant

        child, logoped = ChildFactory(), LogopedFactory()
        grant(child, logoped)
        ChildInvite.objects.create(
            child=child,
            created_by=child.owner,
            code_hash="x",
            expires_at=timezone.now() - timezone.timedelta(minutes=1),
            redeemed_by=logoped,
            redeemed_at=timezone.now() - timezone.timedelta(minutes=30),
        )
        call_command("purge_expired", stdout=io.StringIO())
        assert child.access_grants.count() == 1


class TestNoPersonalDataInLogs:
    """Drive the real flows at DEBUG level and assert that nothing personal
    reaches a log record — neither raw (what our code logs) nor in the
    final console output (what the redacting formatter emits)."""

    SECRETS = ("+998901234567", "998901234567", "Aziza Karimova", "Maxfiy eslatma matni")

    @pytest.fixture
    def console(self, caplog):
        """The project's real console formatter, writing to a string.

        The "django" logger does not propagate to root (see LOGGING), so both
        this handler and pytest's ``caplog`` handler are attached to it too —
        otherwise request/security log lines would go unchecked."""
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(RedactingFormatter("%(name)s %(levelname)s %(message)s"))
        targets = [logging.getLogger(), logging.getLogger("django")]
        saved = [(t, t.level) for t in targets]
        for target in targets:
            target.addHandler(handler)
            target.setLevel(logging.DEBUG)
        logging.getLogger("django").addHandler(caplog.handler)
        yield stream
        logging.getLogger("django").removeHandler(caplog.handler)
        for target, level in saved:
            target.removeHandler(handler)
            target.setLevel(level)

    def _assert_clean(self, caplog, console, *extra):
        text = caplog.text + console.getvalue()
        for secret in (*self.SECRETS, *extra):
            assert secret not in text, f"{secret!r} leaked into the logs"

    def test_otp_flow(self, api_client, caplog, console):
        sms.LocmemSmsBackend.outbox.clear()
        with caplog.at_level(logging.DEBUG):
            api_client.post("/api/v1/auth/otp/request/", {"phone": "+998901234567"})
            code = sms.LocmemSmsBackend.outbox[-1]["code"]
            api_client.post(
                "/api/v1/auth/otp/verify/", {"phone": "+998901234567", "code": "000000"}
            )
            api_client.post(
                "/api/v1/auth/otp/verify/",
                {"phone": "+998901234567", "code": code, "full_name": "Aziza Karimova"},
            )
            api_client.post("/api/v1/auth/otp/verify/", {"phone": "+998901234567", "code": code})
        self._assert_clean(caplog, console, code)

    def test_failing_sms_provider(self, api_client, caplog, console, monkeypatch):
        def boom(self, phone, code):
            raise SmsDeliveryError("down")

        monkeypatch.setattr(sms.LocmemSmsBackend, "send_otp", boom)
        with caplog.at_level(logging.DEBUG):
            api_client.post("/api/v1/auth/otp/request/", {"phone": "+998901234567"})
        self._assert_clean(caplog, console)

    def test_review_login_flow(self, api_client, caplog, console, settings):
        settings.REVIEW_PHONE, settings.REVIEW_OTP = "+998901234567", "424242"
        with caplog.at_level(logging.DEBUG):
            api_client.post("/api/v1/auth/otp/request/", {"phone": "+998901234567"})
            api_client.post(
                "/api/v1/auth/otp/verify/", {"phone": "+998901234567", "code": "424242"}
            )
        self._assert_clean(caplog, console, "424242")

    def test_children_notes_and_invites(self, api_client, caplog, console):
        import uuid

        parent, logoped = ParentFactory(phone="+998901234567"), LogopedFactory()
        with caplog.at_level(logging.DEBUG):
            auth(api_client, parent)
            child_id = str(uuid.uuid4())
            api_client.post(
                "/api/v1/sync/children/",
                {
                    "children": [
                        {"id": child_id, "full_name": "Aziza Karimova", "starting_level": 2}
                    ],
                    "child_diagnoses": [],
                },
                format="json",
            )
            invite = api_client.post(f"/api/v1/children/{child_id}/invites/", {"can_edit": True})
            code = invite.json()["code"]
            auth(api_client, logoped)
            api_client.post("/api/v1/invites/redeem/", {"code": code})
            api_client.post(
                "/api/v1/notes/",
                {"child": child_id, "body": "Maxfiy eslatma matni"},
                format="json",
            )
            api_client.post("/api/v1/invites/redeem/", {"code": "WRONG123"})
            auth(api_client, parent)
            api_client.delete("/api/v1/auth/me/")
        self._assert_clean(caplog, console, code)

    def test_server_error_traceback_is_masked(self, console):
        logger = logging.getLogger("django.request")
        try:
            raise RuntimeError("duplicate key value: Key (phone)=(+998901234567) already exists.")
        except RuntimeError:
            logger.exception("Internal Server Error: /api/v1/auth/otp/verify/")
        assert "+998901234567" not in console.getvalue()
        assert "+99890***4567" in console.getvalue()
