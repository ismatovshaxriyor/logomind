"""Phone OTP: lifecycle, hashing at rest, throttles, blocking."""

import pytest
from django.utils import timezone

from apps.accounts.models import OtpCode, User
from apps.accounts.sms import LocmemSmsBackend, SmsDeliveryError
from apps.common.factories import ParentFactory

pytestmark = pytest.mark.django_db

PHONE = "+998901234567"
REQUEST = "/api/v1/auth/otp/request/"
VERIFY = "/api/v1/auth/otp/verify/"


@pytest.fixture(autouse=True)
def _clear_outbox():
    LocmemSmsBackend.outbox.clear()


def _request_code(api_client, phone=PHONE):
    assert api_client.post(REQUEST, {"phone": phone}).status_code == 200
    return LocmemSmsBackend.outbox[-1]["code"]


class TestOtpLifecycle:
    def test_sms_text_is_uzbek_and_has_the_code(self, api_client):
        code = _request_code(api_client)
        message = LocmemSmsBackend.outbox[-1]["message"]
        assert message.startswith("LogoMind tasdiqlash kodi:")
        assert code in message

    def test_unknown_and_known_phone_look_identical(self, api_client):
        ParentFactory(phone=PHONE)
        known = api_client.post(REQUEST, {"phone": PHONE})
        unknown = api_client.post(REQUEST, {"phone": "+998909999999"})
        assert known.status_code == unknown.status_code == 200
        assert known.json() == unknown.json() == {"detail": "Kod yuborildi."}

    def test_invalid_phone_rejected(self, api_client):
        resp = api_client.post(REQUEST, {"phone": "12345"})
        assert resp.status_code == 400
        assert "phone" in resp.json()

    def test_code_is_stored_hashed_only(self, api_client):
        code = _request_code(api_client)
        otp = OtpCode.objects.get(phone=PHONE)
        assert code not in otp.code_hash
        assert otp.code_hash != code
        assert len(otp.code_hash) == 64

    def test_expired_code_rejected(self, api_client):
        code = _request_code(api_client)
        OtpCode.objects.update(expires_at=timezone.now() - timezone.timedelta(seconds=1))
        resp = api_client.post(VERIFY, {"phone": PHONE, "code": code})
        assert resp.status_code == 400
        assert resp.json() == {"code": ["Kod noto'g'ri yoki muddati o'tgan."]}
        assert not User.objects.filter(phone=PHONE).exists()

    def test_max_attempts_then_even_the_right_code_fails(self, api_client, settings):
        code = _request_code(api_client)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(settings.OTP_MAX_ATTEMPTS):
            assert api_client.post(VERIFY, {"phone": PHONE, "code": wrong}).status_code == 400
        assert api_client.post(VERIFY, {"phone": PHONE, "code": code}).status_code == 400

    def test_new_request_replaces_old_code(self, api_client):
        first = _request_code(api_client)
        second = _request_code(api_client)
        assert OtpCode.objects.filter(phone=PHONE).count() == 1
        if first != second:
            assert api_client.post(VERIFY, {"phone": PHONE, "code": first}).status_code == 400
        assert api_client.post(VERIFY, {"phone": PHONE, "code": second}).status_code == 200

    def test_code_is_bound_to_its_phone(self, api_client):
        from apps.accounts.views import _otp_hash

        assert _otp_hash("+998901111111", "123456") != _otp_hash("+998902222222", "123456")
        code = _request_code(api_client, "+998901111111")
        resp = api_client.post(VERIFY, {"phone": "+998903333333", "code": code})
        assert resp.status_code == 400
        assert not User.objects.filter(phone="+998903333333").exists()

    def test_code_must_be_six_digits(self, api_client):
        resp = api_client.post(VERIFY, {"phone": PHONE, "code": "123"})
        assert resp.status_code == 400

    def test_existing_parent_signs_in_without_duplicate(self, api_client):
        parent = ParentFactory(phone=PHONE)
        code = _request_code(api_client)
        resp = api_client.post(VERIFY, {"phone": PHONE, "code": code})
        assert resp.status_code == 200
        assert resp.json()["user"]["id"] == str(parent.id)
        assert User.objects.filter(phone=PHONE).count() == 1


class TestOtpDelivery:
    def test_provider_failure_is_503_and_leaves_no_code(self, api_client, monkeypatch):
        def boom(self, phone, code):
            raise SmsDeliveryError("provider down")

        monkeypatch.setattr(LocmemSmsBackend, "send_otp", boom)
        resp = api_client.post(REQUEST, {"phone": PHONE})
        assert resp.status_code == 503
        assert resp.json()["detail"].startswith("SMS yuborib bo'lmadi")
        assert not OtpCode.objects.exists()


class TestBlockedUser:
    def test_blocked_parent_cannot_sign_in_by_otp(self, api_client):
        ParentFactory(phone=PHONE, is_active=False)
        code = _request_code(api_client)
        resp = api_client.post(VERIFY, {"phone": PHONE, "code": code})
        assert resp.status_code == 403
        assert resp.json() == {"detail": "Hisobingiz bloklangan."}

    def test_blocked_user_existing_token_stops_working(self, api_client):
        from apps.common.factories import auth

        parent = ParentFactory()
        auth(api_client, parent)
        assert api_client.get("/api/v1/auth/me/").status_code == 200
        parent.is_active = False
        parent.save()
        assert api_client.get("/api/v1/auth/me/").status_code == 401


class TestThrottles:
    def test_otp_request_5_per_minute(self, api_client):
        statuses = [api_client.post(REQUEST, {"phone": PHONE}).status_code for _ in range(6)]
        assert statuses == [200] * 5 + [429]

    def test_otp_verify_15_per_minute(self, api_client):
        statuses = [
            api_client.post(VERIFY, {"phone": PHONE, "code": "000000"}).status_code
            for _ in range(16)
        ]
        assert statuses[:15] == [400] * 15
        assert statuses[15] == 429

    def test_register_5_per_minute(self, api_client):
        statuses = []
        for i in range(6):
            resp = api_client.post(
                "/api/v1/auth/register/",
                {
                    "email": f"t{i}@example.com",
                    "password": "long-enough-pass",
                    "full_name": "T",
                    "role": "logoped",
                },
            )
            statuses.append(resp.status_code)
        assert statuses == [201] * 5 + [429]

    def test_login_10_per_minute(self, api_client):
        body = {"email": "nobody@example.com", "password": "wrong-pass-1"}
        statuses = [api_client.post("/api/v1/auth/login/", body).status_code for _ in range(11)]
        assert statuses == [400] * 10 + [429]

    def test_invite_redeem_10_per_minute_per_user(self, api_client):
        from apps.common.factories import LogopedFactory, auth

        auth(api_client, LogopedFactory())
        statuses = [
            api_client.post("/api/v1/invites/redeem/", {"code": "ABCDEFGH"}).status_code
            for _ in range(11)
        ]
        assert statuses == [400] * 10 + [429]
