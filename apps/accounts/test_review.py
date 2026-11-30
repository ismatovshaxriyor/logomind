"""B11 — App Review login."""

import pytest

from apps.accounts.models import OtpCode, Role, User
from apps.accounts.sms import LocmemSmsBackend

pytestmark = pytest.mark.django_db

REQUEST = "/api/v1/auth/otp/request/"
VERIFY = "/api/v1/auth/otp/verify/"
REVIEW_PHONE = "+998900000001"
REVIEW_OTP = "424242"


@pytest.fixture(autouse=True)
def _clear_outbox():
    LocmemSmsBackend.outbox.clear()


@pytest.fixture
def review_on(settings):
    settings.REVIEW_PHONE = REVIEW_PHONE
    settings.REVIEW_OTP = REVIEW_OTP


class TestReviewEnabled:
    def test_no_sms_is_sent_to_the_review_phone(self, api_client, review_on):
        resp = api_client.post(REQUEST, {"phone": REVIEW_PHONE})
        assert resp.status_code == 200
        assert resp.json() == {"detail": "Kod yuborildi."}
        assert LocmemSmsBackend.outbox == []
        assert not OtpCode.objects.exists()

    def test_review_code_signs_in_as_parent(self, api_client, review_on):
        api_client.post(REQUEST, {"phone": REVIEW_PHONE})
        resp = api_client.post(VERIFY, {"phone": REVIEW_PHONE, "code": REVIEW_OTP})
        assert resp.status_code == 200
        assert resp.json()["user"]["role"] == Role.PARENT
        assert User.objects.filter(phone=REVIEW_PHONE).count() == 1

    def test_phone_formatting_does_not_matter(self, api_client, review_on):
        resp = api_client.post(VERIFY, {"phone": "+998 90 000 00 01", "code": REVIEW_OTP})
        assert resp.status_code == 200

    def test_wrong_code_rejected(self, api_client, review_on):
        resp = api_client.post(VERIFY, {"phone": REVIEW_PHONE, "code": "000000"})
        assert resp.status_code == 400

    def test_review_code_does_not_work_for_other_phones(self, api_client, review_on):
        resp = api_client.post(VERIFY, {"phone": "+998905555555", "code": REVIEW_OTP})
        assert resp.status_code == 400
        assert not User.objects.filter(phone="+998905555555").exists()

    def test_other_phones_still_get_real_sms(self, api_client, review_on):
        api_client.post(REQUEST, {"phone": "+998905555555"})
        assert len(LocmemSmsBackend.outbox) == 1


class TestReviewDisabled:
    @pytest.mark.parametrize(
        ("phone", "otp"),
        [("", ""), (REVIEW_PHONE, ""), ("", REVIEW_OTP)],
        ids=["both", "no-otp", "no-phone"],
    )
    def test_off_unless_both_are_set(self, api_client, settings, phone, otp):
        settings.REVIEW_PHONE, settings.REVIEW_OTP = phone, otp
        api_client.post(REQUEST, {"phone": REVIEW_PHONE})
        # The normal path ran: a real SMS went out and a hashed code is stored.
        assert len(LocmemSmsBackend.outbox) == 1
        assert OtpCode.objects.filter(phone=REVIEW_PHONE).exists()

    def test_fixed_code_rejected_without_a_request(self, api_client, settings):
        settings.REVIEW_PHONE, settings.REVIEW_OTP = "", REVIEW_OTP
        resp = api_client.post(VERIFY, {"phone": REVIEW_PHONE, "code": REVIEW_OTP})
        assert resp.status_code == 400


class TestReviewConfigChecks:
    def test_half_configured_warns(self, settings):
        from apps.accounts.checks import check_review_login

        settings.REVIEW_PHONE, settings.REVIEW_OTP = REVIEW_PHONE, ""
        assert [m.id for m in check_review_login(None)] == ["accounts.W001"]

    def test_bad_otp_is_an_error(self, settings):
        from apps.accounts.checks import check_review_login

        settings.REVIEW_PHONE, settings.REVIEW_OTP = REVIEW_PHONE, "12"
        assert [m.id for m in check_review_login(None)] == ["accounts.E002"]

    def test_valid_config_is_clean(self, settings):
        from apps.accounts.checks import check_review_login

        settings.REVIEW_PHONE, settings.REVIEW_OTP = REVIEW_PHONE, REVIEW_OTP
        assert check_review_login(None) == []
