"""Django admin — deliberately tiny.

The operator may see accounts and block them, and manage content. Nothing
else is registered: children, sessions, answers, assessments, assignments,
notes, grants and invites must never be browsable by whoever runs the
server. ``apps.accounts.tests`` fails if anything else gets registered.
"""

import contextlib

from django.contrib import admin
from django.contrib.admin.sites import NotRegistered
from django.contrib.auth.models import Group
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .models import User

# Registered by Django / SimpleJWT; the token tables expose raw JWTs.
for _model in (Group, OutstandingToken, BlacklistedToken):
    with contextlib.suppress(NotRegistered):
        admin.site.unregister(_model)


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    """Read-only except for ``is_active`` — i.e. blocking."""

    ordering = ("-date_joined",)
    list_display = ("id", "role", "full_name", "email", "phone", "is_active", "date_joined")
    list_filter = ("role", "is_active")
    search_fields = ("email", "phone", "full_name")
    fields = (
        "id",
        "role",
        "full_name",
        "email",
        "phone",
        "is_staff",
        "is_superuser",
        "date_joined",
        "last_login",
        "is_active",
    )
    readonly_fields = tuple(f for f in fields if f != "is_active")
    actions = ["block_users", "unblock_users"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    @admin.action(description="Tanlangan foydalanuvchilarni bloklash")
    def block_users(self, request, queryset):
        # Never lock yourself out of the admin.
        queryset.exclude(pk=request.user.pk).update(is_active=False)

    @admin.action(description="Tanlangan foydalanuvchilarni blokdan chiqarish")
    def unblock_users(self, request, queryset):
        queryset.update(is_active=True)
