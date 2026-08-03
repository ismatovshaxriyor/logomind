from django.contrib import admin

from .models import Assignment, SessionNote


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ("id", "child", "exercise_slug", "assigned_by", "due_at", "completed_at")
    search_fields = ("child__full_name", "exercise_slug")


@admin.register(SessionNote)
class SessionNoteAdmin(admin.ModelAdmin):
    list_display = ("id", "child", "author", "session", "created_at")
    search_fields = ("child__full_name", "body")
