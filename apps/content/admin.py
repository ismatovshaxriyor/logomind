from django.contrib import admin

from .models import ContentPack, Exercise


@admin.register(ContentPack)
class ContentPackAdmin(admin.ModelAdmin):
    list_display = ("id", "version", "channel", "is_current", "published_at")
    list_filter = ("channel", "is_current")
    readonly_fields = ("archives",)  # written by `manage.py publish_media`


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = ("slug", "pack", "module_code", "level")
    list_filter = ("module_code", "level")
    search_fields = ("slug",)
    readonly_fields = ("module_code", "level", "diagnoses", "age_min_months", "age_max_months")
