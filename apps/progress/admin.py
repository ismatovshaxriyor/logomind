from django.contrib import admin

from .models import Answer, Assessment, Reward, Session


class AnswerInline(admin.TabularInline):
    model = Answer
    extra = 0


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ("id", "child", "exercise_slug", "started_at", "finished_at")
    list_filter = ("exercise_slug",)
    search_fields = ("child__full_name", "exercise_slug")
    inlines = [AnswerInline]


@admin.register(Reward)
class RewardAdmin(admin.ModelAdmin):
    list_display = ("id", "child", "session", "kind", "awarded_at")
    search_fields = ("child__full_name", "kind")


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    list_display = ("id", "child", "intake_band", "assessed_at", "assessed_by")
    list_filter = ("intake_band",)
    search_fields = ("child__full_name",)
