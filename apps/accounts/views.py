"""Sign-in — see docs/contract/backend-map.md "What is not built #1".

Nothing about this backend is required for the app to function; these
endpoints exist purely to let the sync path (device -> server) authenticate.
"""

import contextlib
import hashlib
import secrets

from django.conf import settings
from django.core.cache import cache
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import RetrieveUpdateAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView as _TokenRefreshView

from apps.common.throttles import (
    LoginRateThrottle,
    OtpRequestRateThrottle,
    OtpVerifyRateThrottle,
    RegisterRateThrottle,
)

from .models import Role, User
from .serializers import (
    LoginSerializer,
    MeSerializer,
    OtpRequestSerializer,
    OtpVerifySerializer,
    RegisterSerializer,
)
from .sms import get_backend

OTP_CACHE_KEY = "otp:{phone}"


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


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
    single local row on the device (see docs/contract/backend-map.md, done-when #1)."""

    def post(self, request):
        refresh = request.data.get("refresh")
        if not refresh:
            return Response({"refresh": ["Majburiy."]}, status=status.HTTP_400_BAD_REQUEST)
        with contextlib.suppress(TokenError):
            RefreshToken(refresh).blacklist()
        return Response(status=status.HTTP_205_RESET_CONTENT)


@extend_schema(tags=["Auth"])
class OtpRequestView(APIView):
    """Request a phone OTP. Always 200 — never reveals whether the phone
    already has an account."""

    permission_classes = [AllowAny]
    throttle_classes = [OtpRequestRateThrottle]
    serializer_class = OtpRequestSerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]

        code = f"{secrets.randbelow(1_000_000):06d}"
        cache.set(
            OTP_CACHE_KEY.format(phone=phone),
            {"hash": _hash_code(code), "attempts": 0},
            timeout=settings.OTP_TTL_SECONDS,
        )
        get_backend().send(phone, code)
        return Response({"detail": "Kod yuborildi."})


@extend_schema(tags=["Auth"])
class OtpVerifyView(APIView):
    """Verify a phone OTP. Creates the parent account on first success —
    there is no separate registration step for parents."""

    permission_classes = [AllowAny]
    throttle_classes = [OtpVerifyRateThrottle]
    serializer_class = OtpVerifySerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]
        code = serializer.validated_data["code"]
        full_name = serializer.validated_data.get("full_name", "")

        key = OTP_CACHE_KEY.format(phone=phone)
        cached = cache.get(key)
        error = {"code": ["Kod noto'g'ri yoki muddati o'tgan."]}

        if not cached or cached["attempts"] >= settings.OTP_MAX_ATTEMPTS:
            return Response(error, status=status.HTTP_400_BAD_REQUEST)

        if cached["hash"] != _hash_code(code):
            cached["attempts"] += 1
            cache.set(key, cached, timeout=settings.OTP_TTL_SECONDS)
            return Response(error, status=status.HTTP_400_BAD_REQUEST)

        cache.delete(key)

        user, _created = User.objects.get_or_create(
            phone=phone, defaults={"role": Role.PARENT, "full_name": full_name}
        )
        if full_name and not user.full_name:
            user.full_name = full_name
            user.save(update_fields=["full_name"])

        return Response(_tokens_for(user))


@extend_schema(tags=["Auth"])
class MeView(RetrieveUpdateAPIView):
    """Replaces reading `profiles` directly. Only full_name is writable —
    role/email/phone are identity, not settings."""

    serializer_class = MeSerializer

    def get_object(self):
        return self.request.user


@extend_schema(tags=["Auth"])
class TokenRefreshView(_TokenRefreshView):
    """Re-exported with an explicit tag — SimpleJWT's own view has none."""
