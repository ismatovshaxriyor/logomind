from rest_framework import serializers

from apps.common.sync import PushSerializer

from .access import can_write_child
from .models import Child, ChildAccess, ChildDiagnosis


class ChildPushSerializer(PushSerializer):
    """A child with no existing row is created with the pushing user as
    owner. A child that already exists may only be updated by someone
    writable_by() allows — owner, or a grantee with can_edit."""

    full_name = serializers.CharField(max_length=150)
    birth_date = serializers.DateField(required=False, allow_null=True)
    starting_level = serializers.IntegerField(min_value=1, max_value=4)

    def validate(self, attrs):
        request = self.context["request"]
        existing = Child.objects.filter(pk=attrs["id"]).first()
        if existing is None:
            attrs["_owner_id"] = request.user.id
        else:
            if not can_write_child(request.user, existing.id):
                raise serializers.ValidationError("Bu bolani tahrirlashga ruxsat yo'q.")
            attrs["_owner_id"] = existing.owner_id
        return attrs

    def build_instance(self, validated_data):
        return Child(
            id=validated_data["id"],
            owner_id=validated_data["_owner_id"],
            full_name=validated_data["full_name"],
            birth_date=validated_data.get("birth_date"),
            starting_level=validated_data["starting_level"],
        )


class ChildDiagnosisPushSerializer(PushSerializer):
    child_id = serializers.UUIDField()
    code = serializers.CharField(max_length=100)
    label = serializers.CharField(max_length=200, required=False, allow_blank=True)

    def validate(self, attrs):
        request = self.context["request"]
        if not can_write_child(request.user, attrs["child_id"]):
            raise serializers.ValidationError("Bu bolani tahrirlashga ruxsat yo'q.")
        return attrs

    def build_instance(self, validated_data):
        return ChildDiagnosis(
            id=validated_data["id"],
            child_id=validated_data["child_id"],
            code=validated_data["code"],
            label=validated_data.get("label", ""),
        )


class ChildInviteRequestSerializer(serializers.Serializer):
    can_edit = serializers.BooleanField(required=False, default=False)


class InviteRedeemSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32)


class ChildAccessSerializer(serializers.ModelSerializer):
    grantee_id = serializers.UUIDField(source="grantee.id", read_only=True)
    grantee_name = serializers.CharField(source="grantee.full_name", read_only=True)
    grantee_role = serializers.CharField(source="grantee.role", read_only=True)

    class Meta:
        model = ChildAccess
        fields = ["id", "grantee_id", "grantee_name", "grantee_role", "can_edit", "created_at"]


class CaseloadSerializer(serializers.ModelSerializer):
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = Child
        fields = ["id", "full_name", "birth_date", "starting_level", "can_edit"]

    def get_can_edit(self, obj) -> bool:
        request = self.context["request"]
        for grant in obj.access_grants.all():  # prefetched by the view — no N+1
            if grant.grantee_id == request.user.id:
                return grant.can_edit
        return False
