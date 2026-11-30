"""Custom DRF throttles for abuse-sensitive endpoints.

Each class's ``scope`` maps to a rate in
``settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']``.
"""

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    """Limit login attempts per IP — slows credential-stuffing."""

    scope = "login"


class RegisterRateThrottle(AnonRateThrottle):
    """Limit account creation per IP — slows bulk sign-up abuse."""

    scope = "register"


class OtpRequestRateThrottle(AnonRateThrottle):
    """Limit OTP-send requests per IP — slows SMS-bombing a phone number."""

    scope = "otp_request"


class OtpVerifyRateThrottle(AnonRateThrottle):
    """Limit OTP-verify attempts per IP — slows code brute-force."""

    scope = "otp_verify"


class InviteRedeemRateThrottle(UserRateThrottle):
    """Limit invite-redeem attempts per user — slows invite-code guessing."""

    scope = "invite_redeem"


class RecordingUploadThrottle(UserRateThrottle):
    """Caps uploads per user — recordings are the only thing here that costs disk."""

    scope = "recording_upload"
