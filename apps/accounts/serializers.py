from django.contrib.auth import authenticate
from rest_framework import serializers

from .models import Role, User
from .validators import normalize_phone


class MeSerializer(serializers.ModelSerializer):
    """profiles.role, read after sign-in and cached locally by the client."""

    class Meta:
        model = User
        fields = ["id", "role", "full_name", "email", "phone"]
        read_only_fields = ["id", "role", "email", "phone"]


class RegisterSerializer(serializers.ModelSerializer):
    """Email + password sign-up — logoped/center only. Parents never register
    this way; see OtpVerifySerializer, which creates their account on first
    successful OTP verify."""

    password = serializers.CharField(write_only=True, min_length=8)
    role = serializers.ChoiceField(choices=[Role.LOGOPED, Role.CENTER])

    class Meta:
        model = User
        fields = ["email", "password", "full_name", "role"]

    def validate_email(self, value):
        value = User.objects.normalize_email(value)
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Bu email allaqachon ro'yxatdan o'tgan.")
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = authenticate(email=attrs["email"], password=attrs["password"])
        if user is None or not user.is_active:
            raise serializers.ValidationError("Email yoki parol noto'g'ri.")
        attrs["user"] = user
        return attrs


class OtpRequestSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=32)

    def validate_phone(self, value):
        return normalize_phone(value)


class OtpVerifySerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=32)
    code = serializers.CharField(min_length=6, max_length=6)
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=150)

    def validate_phone(self, value):
        return normalize_phone(value)
