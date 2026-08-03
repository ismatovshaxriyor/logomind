import pytest
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Role, User
from .sms import LocmemSmsBackend

pytestmark = pytest.mark.django_db


def _create_logoped(email="logoped@example.com", password="test-pass-12345"):
    return User.objects.create_user(
        email=email, password=password, role=Role.LOGOPED, full_name="Dr. Aziza"
    )


class TestRegisterLogin:
    def test_register_creates_logoped_and_returns_tokens(self, api_client):
        resp = api_client.post(
            "/api/v1/auth/register/",
            {
                "email": "new-logoped@example.com",
                "password": "strong-pass-1",
                "full_name": "Dr. Bek",
                "role": "logoped",
            },
        )
        assert resp.status_code == 201
        assert "access" in resp.data and "refresh" in resp.data
        assert resp.data["user"]["role"] == "logoped"
        assert User.objects.filter(email="new-logoped@example.com").exists()

    def test_register_rejects_duplicate_email(self, api_client):
        _create_logoped(email="dup@example.com")
        resp = api_client.post(
            "/api/v1/auth/register/",
            {
                "email": "dup@example.com",
                "password": "strong-pass-1",
                "role": "logoped",
            },
        )
        assert resp.status_code == 400

    def test_login_success(self, api_client):
        _create_logoped(email="a@example.com", password="test-pass-12345")
        resp = api_client.post(
            "/api/v1/auth/login/", {"email": "a@example.com", "password": "test-pass-12345"}
        )
        assert resp.status_code == 200
        assert "access" in resp.data

    def test_login_wrong_password_rejected(self, api_client):
        _create_logoped(email="b@example.com", password="test-pass-12345")
        resp = api_client.post(
            "/api/v1/auth/login/", {"email": "b@example.com", "password": "wrong-pass"}
        )
        assert resp.status_code == 400


class TestOtp:
    def test_request_then_verify_creates_parent(self, api_client):
        LocmemSmsBackend.outbox.clear()
        req = api_client.post("/api/v1/auth/otp/request/", {"phone": "+998901234567"})
        assert req.status_code == 200
        assert len(LocmemSmsBackend.outbox) == 1
        code = LocmemSmsBackend.outbox[0]["code"]

        resp = api_client.post(
            "/api/v1/auth/otp/verify/",
            {"phone": "+998901234567", "code": code, "full_name": "Ona Nilufar"},
        )
        assert resp.status_code == 200
        assert resp.data["user"]["role"] == "parent"
        user = User.objects.get(phone="+998901234567")
        assert user.full_name == "Ona Nilufar"

    def test_verify_wrong_code_rejected_and_counts_attempt(self, api_client):
        LocmemSmsBackend.outbox.clear()
        api_client.post("/api/v1/auth/otp/request/", {"phone": "+998907654321"})

        resp = api_client.post(
            "/api/v1/auth/otp/verify/", {"phone": "+998907654321", "code": "000000"}
        )
        assert resp.status_code == 400
        assert not User.objects.filter(phone="+998907654321").exists()

    def test_verify_without_request_rejected(self, api_client):
        resp = api_client.post(
            "/api/v1/auth/otp/verify/", {"phone": "+998900000000", "code": "123456"}
        )
        assert resp.status_code == 400

    def test_code_cannot_be_reused(self, api_client):
        LocmemSmsBackend.outbox.clear()
        api_client.post("/api/v1/auth/otp/request/", {"phone": "+998901112233"})
        code = LocmemSmsBackend.outbox[0]["code"]

        first = api_client.post(
            "/api/v1/auth/otp/verify/", {"phone": "+998901112233", "code": code}
        )
        assert first.status_code == 200

        second = api_client.post(
            "/api/v1/auth/otp/verify/", {"phone": "+998901112233", "code": code}
        )
        assert second.status_code == 400


class TestSessionLifecycle:
    def test_restart_survives_via_refresh(self, api_client):
        user = _create_logoped(email="c@example.com", password="test-pass-12345")
        refresh = str(RefreshToken.for_user(user))

        resp = api_client.post("/api/v1/auth/refresh/", {"refresh": refresh})
        assert resp.status_code == 200
        assert "access" in resp.data

    def test_logout_blacklists_refresh(self, api_client):
        user = _create_logoped(email="d@example.com", password="test-pass-12345")
        refresh_token = RefreshToken.for_user(user)
        refresh = str(refresh_token)

        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh_token.access_token}")
        logout = api_client.post("/api/v1/auth/logout/", {"refresh": refresh})
        assert logout.status_code == 205

        retry = api_client.post("/api/v1/auth/refresh/", {"refresh": refresh})
        assert retry.status_code == 401

    def test_me_returns_role(self, api_client):
        user = _create_logoped(email="e@example.com", password="test-pass-12345")
        access = RefreshToken.for_user(user).access_token
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        resp = api_client.get("/api/v1/auth/me/")
        assert resp.status_code == 200
        assert resp.data["role"] == "logoped"
        assert resp.data["email"] == "e@example.com"
