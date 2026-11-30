"""The single access-control implementation for child-scoped data.

Translates docs/contract/backend-map.md's `can_read_child(uuid)` / `can_write_child(uuid)`
SECURITY DEFINER functions into Django. Every app that touches a child-scoped
table (progress, clinical) imports `can_read_child` / `can_write_child` from
here — nothing re-implements this check. Deleting a child stays with the
owner alone, enforced by `IsChildOwner`.
"""

from rest_framework.permissions import BasePermission

from .models import Child


def can_read_child(user, child_id) -> bool:
    return Child.objects.readable_by(user).filter(pk=child_id).exists()


def can_write_child(user, child_id) -> bool:
    return Child.objects.writable_by(user).filter(pk=child_id).exists()


class CanReadChild(BasePermission):
    """Object-level: `obj` is the Child, or any object with a `child` FK."""

    message = "Bu bolani o'qishga ruxsat yo'q."

    def has_object_permission(self, request, view, obj):
        child = obj if isinstance(obj, Child) else obj.child
        return can_read_child(request.user, child.id)


class CanWriteChild(BasePermission):
    """Object-level: `obj` is the Child, or any object with a `child` FK."""

    message = "Bu bolani tahrirlashga ruxsat yo'q."

    def has_object_permission(self, request, view, obj):
        child = obj if isinstance(obj, Child) else obj.child
        return can_write_child(request.user, child.id)


class IsChildOwner(BasePermission):
    """Deleting a child stays with the owner alone — a therapist with edit
    access cannot destroy a clinical record."""

    message = "Faqat bola egasi bu amalni bajara oladi."

    def has_object_permission(self, request, view, obj):
        child = obj if isinstance(obj, Child) else obj.child
        return child.owner_id == request.user.id
