"""children, child_diagnoses (push), child_access (invite/redeem/revoke) —
see docs/contract/backend-map.md "What is not built #2"."""

import secrets

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.generics import DestroyAPIView, ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.hashing import keyed_hash
from apps.common.sync import process_push_rows
from apps.common.throttles import InviteRedeemRateThrottle

from .access import IsChildOwner
from .models import Child, ChildAccess, ChildDiagnosis, ChildInvite
from .serializers import (
    CaseloadSerializer,
    ChildAccessSerializer,
    ChildDiagnosisPushSerializer,
    ChildInviteRequestSerializer,
    ChildPushSerializer,
    InviteRedeemSerializer,
)


def _hash_code(code: str) -> str:
    # Keyed (HMAC) — an 8-hex-char code is trivially brute-forced from a
    # plain hash; see apps.common.hashing.
    return keyed_hash("invite", code)


@extend_schema(tags=["Children"], request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class ChildrenPushView(APIView):
    """_pushChildren — pushes `children` and `child_diagnoses` together in
    one call, exactly like the device does."""

    def post(self, request):
        payload = request.data
        if not isinstance(payload, dict):
            return Response({"detail": "Tana obyekt bo'lishi kerak."}, status=400)

        children_rows = payload.get("children", [])
        diagnosis_rows = payload.get("child_diagnoses", [])
        if not isinstance(children_rows, list) or not isinstance(diagnosis_rows, list):
            return Response(
                {"detail": "children va child_diagnoses massiv bo'lishi kerak."}, status=400
            )

        with transaction.atomic():
            children_result = process_push_rows(
                serializer_class=ChildPushSerializer,
                model=Child,
                rows=children_rows,
                request=request,
                unique_fields=["id"],
                update_fields=["full_name", "birth_date", "starting_level", "updated_at"],
            )
            diagnoses_result = process_push_rows(
                serializer_class=ChildDiagnosisPushSerializer,
                model=ChildDiagnosis,
                rows=diagnosis_rows,
                request=request,
                unique_fields=["id"],
                update_fields=["code", "label"],
            )

        return Response({"children": children_result, "child_diagnoses": diagnoses_result})


@extend_schema(tags=["Children"], responses={204: None})
class ChildDeleteView(DestroyAPIView):
    """Deleting a child stays with the owner alone."""

    queryset = Child.objects.all()
    permission_classes = [IsAuthenticated, IsChildOwner]


@extend_schema(
    tags=["Children"], request=ChildInviteRequestSerializer, responses=OpenApiTypes.OBJECT
)
class ChildInviteCreateView(APIView):
    """Parent generates a short-lived, one-time invite for one child. A
    therapist must never discover children by browsing — this is the only
    way access starts."""

    def post(self, request, child_id):
        child = get_object_or_404(Child.objects.owned_by(request.user), pk=child_id)
        serializer = ChildInviteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        code = secrets.token_hex(4).upper()
        invite = ChildInvite.objects.create(
            child=child,
            created_by=request.user,
            code_hash=_hash_code(code),
            can_edit=serializer.validated_data["can_edit"],
        )
        return Response(
            {"code": code, "can_edit": invite.can_edit, "expires_at": invite.expires_at},
            status=201,
        )


@extend_schema(tags=["Children"], request=InviteRedeemSerializer, responses=OpenApiTypes.OBJECT)
class InviteRedeemView(APIView):
    """Therapist redeems the code the parent shared out-of-band. Writes one
    child_access row and marks the invite spent."""

    throttle_classes = [InviteRedeemRateThrottle]

    def post(self, request):
        serializer = InviteRedeemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code_hash = _hash_code(serializer.validated_data["code"].strip().upper())

        with transaction.atomic():
            # Lock the invite row: two simultaneous redeems of one code must
            # not both succeed.
            invite = (
                ChildInvite.objects.select_for_update(of=("self",))
                .select_related("child")
                .filter(code_hash=code_hash)
                .first()
            )
            if invite is None or invite.is_redeemed or invite.is_expired:
                return Response(
                    {"code": ["Kod noto'g'ri, muddati o'tgan yoki allaqachon ishlatilgan."]},
                    status=400,
                )
            if invite.child.owner_id == request.user.id:
                return Response({"code": ["O'z bolangizga ruxsat so'ray olmaysiz."]}, status=400)

            ChildAccess.objects.update_or_create(
                child=invite.child,
                grantee=request.user,
                defaults={"can_edit": invite.can_edit},
            )
            invite.redeemed_at = timezone.now()
            invite.redeemed_by = request.user
            invite.save(update_fields=["redeemed_at", "redeemed_by"])

        return Response({"child_id": str(invite.child_id), "can_edit": invite.can_edit})


@extend_schema(tags=["Children"])
class ChildAccessListView(ListAPIView):
    """Owner-only: who currently has access to this child."""

    serializer_class = ChildAccessSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ChildAccess.objects.none()
        child = get_object_or_404(
            Child.objects.owned_by(self.request.user), pk=self.kwargs["child_id"]
        )
        return child.access_grants.select_related("grantee")


@extend_schema(tags=["Children"], responses={204: None})
class ChildAccessRevokeView(APIView):
    """Deletes the grant. Access disappears immediately — the next caseload
    query for the grantee filters through the same writable_by/readable_by
    querysets, so there is no separate cache or flag to clear."""

    def delete(self, request, child_id, grant_id):
        child = get_object_or_404(Child.objects.owned_by(request.user), pk=child_id)
        deleted, _ = child.access_grants.filter(pk=grant_id).delete()
        if not deleted:
            return Response(status=404)
        return Response(status=204)


@extend_schema(tags=["Children"])
class CaseloadView(ListAPIView):
    """Children granted to the current (therapist/center) user — never
    children they own, since a therapist owns none by design."""

    serializer_class = CaseloadSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Child.objects.none()
        return (
            Child.objects.filter(access_grants__grantee=self.request.user)
            .distinct()
            .prefetch_related("access_grants")
        )
