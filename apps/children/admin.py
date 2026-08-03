from django.contrib import admin

from .models import Child, ChildAccess, ChildDiagnosis, ChildInvite


class ChildDiagnosisInline(admin.TabularInline):
    model = ChildDiagnosis
    extra = 0


@admin.register(Child)
class ChildAdmin(admin.ModelAdmin):
    list_display = ("id", "full_name", "owner", "starting_level", "created_at")
    search_fields = ("full_name", "owner__email", "owner__phone")
    list_filter = ("starting_level",)
    inlines = [ChildDiagnosisInline]


@admin.register(ChildAccess)
class ChildAccessAdmin(admin.ModelAdmin):
    list_display = ("id", "child", "grantee", "can_edit", "created_at")
    search_fields = ("child__full_name", "grantee__email", "grantee__phone")


@admin.register(ChildInvite)
class ChildInviteAdmin(admin.ModelAdmin):
    list_display = ("id", "child", "created_by", "can_edit", "expires_at", "redeemed_at")
    search_fields = ("child__full_name",)
