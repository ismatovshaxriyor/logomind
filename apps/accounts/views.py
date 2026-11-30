"""Sign-in — see docs/contract/accounts.md.

Nothing about this backend is required for the app to function; these
endpoints exist purely to let the sync path (device -> server) authenticate.

Privacy: no view here logs the phone number, the OTP, or the request body.
"""

import contextlib
import logging
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.generics import RetrieveUpdateDestroyAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView as _TokenRefreshView

from apps.common.hashing import constant_time_equal, keyed_hash
from apps.common.throttles import (
    LoginRateThrottle,
    OtpRequestRateThrottle,
    OtpVerifyRateThrottle,
    RegisterRateThrottle,
)

from . import review
from .models import OtpCode, Role, User
from .serializers import (
    LoginSerializer,
    MeSerializer,
    OtpRequestSerializer,
    OtpVerifySerializer,
    RegisterSerializer,
)
from .services import delete_account
from .sms import SmsDeliveryError, send_otp

logger = logging.getLogger(__name__)


def _otp_hash(phone: str, code: str) -> str:
    # The phone is part of the keyed input: a code is only valid for the
    # number it was issued to.
    return keyed_hash("otp", f"{phone}:{code}")


def _tokens_for(user: User) -> dict:
    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "user": MeSerializer(user).data,
    }


@extend_schema(tags=["Auth"])
class RegisterView(APIView):
    """Email + password sign-up for therapists and centres."""

    permission_classes = [AllowAny]
    throttle_classes = [RegisterRateThrottle]
    serializer_class = RegisterSerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(_tokens_for(user), status=status.HTTP_201_CREATED)


@extend_schema(tags=["Auth"])
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]
    serializer_class = LoginSerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(_tokens_for(serializer.validated_data["user"]))


@extend_schema(
    tags=["Auth"],
    request={"application/json": {"type": "object", "properties": {"refresh": {"type": "string"}}}},
    responses={205: None},
)
class LogoutView(APIView):
    """Blacklists the given refresh token. Stops sync — it does not touch a
    single local row on the device (see docs/contract/backend-map.md)."""

    def post(self, request):
        refresh = request.data.get("refresh")
        if not refresh:
            return Response(
                {"refresh": ["Bu maydon majburiy."]}, status=status.HTTP_400_BAD_REQUEST
            )
        with contextlib.suppress(TokenError):
            RefreshToken(refresh).blacklist()
        return Response(status=status.HTTP_205_RESET_CONTENT)


@extend_schema(
    tags=["Auth"],
    responses={
        200: OpenApiResponse(description='`{"detail": "Kod yuborildi."}`'),
        503: OpenApiResponse(description="SMS provayderi xabarni yetkaza olmadi."),
    },
)
class OtpRequestView(APIView):
    """Request a phone OTP. Always 200 — never reveals whether the phone
    already has an account. The only other outcome is 503, when the SMS
    provider itself is down (independent of the phone)."""

    permission_classes = [AllowAny]
    throttle_classes = [OtpRequestRateThrottle]
    serializer_class = OtpRequestSerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]

        if review.is_review_phone(phone):
            # B11: reviewers' number — nothing is sent, nothing is stored.
            return Response({"detail": "Kod yuborildi."})

        code = f"{secrets.randbelow(1_000_000):06d}"
        OtpCode.objects.update_or_create(
            phone=phone,
            defaults={
                "code_hash": _otp_hash(phone, code),
                "attempts": 0,
                "expires_at": timezone.now() + timezone.timedelta(seconds=settings.OTP_TTL_SECONDS),
            },
        )
        try:
            send_otp(phone, code)
        except SmsDeliveryError:
            OtpCode.objects.filter(phone=phone).delete()
            return Response(
                {"detail": "SMS yuborib bo'lmadi. Birozdan keyin qayta urinib ko'ring."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"detail": "Kod yuborildi."})


@extend_schema(tags=["Auth"])
class OtpVerifyView(APIView):
    """Verify a phone OTP. Creates the parent account on first success —
    there is no separate registration step for parents."""

    permission_classes = [AllowAny]
    throttle_classes = [OtpVerifyRateThrottle]
    serializer_class = OtpVerifySerializer

    ERROR = {"code": ["Kod noto'g'ri yoki muddati o'tgan."]}

    def _code_is_valid(self, phone: str, code: str) -> bool:
        if review.is_review_phone(phone):
            return review.code_matches(code)

        with transaction.atomic():
            otp = OtpCode.objects.select_for_update().filter(phone=phone).first()
            if (
                otp is None
                or otp.expires_at <= timezone.now()
                or otp.attempts >= settings.OTP_MAX_ATTEMPTS
            ):
                return False
            if not constant_time_equal(otp.code_hash, _otp_hash(phone, code)):
                otp.attempts += 1
                otp.save(update_fields=["attempts"])
                return False
            otp.delete()  # a code is single-use
            return True

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]
        code = serializer.validated_data["code"]
        full_name = serializer.validated_data.get("full_name", "")

        if not self._code_is_valid(phone, code):
            return Response(self.ERROR, status=status.HTTP_400_BAD_REQUEST)

        user, _created = User.objects.get_or_create(
            phone=phone, defaults={"role": Role.PARENT, "full_name": full_name}
        )
        if not user.is_active:
            return Response({"detail": "Hisobingiz bloklangan."}, status=status.HTTP_403_FORBIDDEN)
        if full_name and not user.full_name:
            user.full_name = full_name
            user.save(update_fields=["full_name"])

        return Response(_tokens_for(user))


@extend_schema(tags=["Auth"])
class MeView(RetrieveUpdateDestroyAPIView):
    """``GET``/``PATCH``: replaces reading `profiles` directly (only
    full_name is writable — role/email/phone are identity, not settings).

    ``DELETE`` (B10): permanently deletes the account and all its data —
    required by the App Store / Google Play. ``204``, no body."""

    serializer_class = MeSerializer

    def get_object(self):
        return self.request.user

    @extend_schema(responses={204: None})
    def delete(self, request, *args, **kwargs):
        delete_account(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Auth"])
class TokenRefreshView(_TokenRefreshView):
    """Re-exported with an explicit tag — SimpleJWT's own view has none."""
