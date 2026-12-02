from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from .models import (
    ActivityFeed,
    ActivityImage,
    DailyActivity,
    Notification,
    Task,
    TaskOccurrenceCompletion,
    UserProfile,
)


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    extra = 0


class UserAdmin(BaseUserAdmin):
    inlines = [UserProfileInline]
    list_display = ("username", "first_name", "last_name", "email", "is_staff", "is_active")


admin.site.unregister(User)
admin.site.register(User, UserAdmin)
admin.site.site_header = "KAVE Things Administration"
admin.site.site_title = "KAVE Things Admin"
admin.site.index_title = "Shared workspace administration"


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = (
        "title", "assigned_to", "due_date", "priority", "category",
        "is_completed", "recurrence", "created_by",
    )
    list_filter = ("is_completed", "priority", "category", "recurrence")
    search_fields = ("title", "description")
    date_hierarchy = "due_date"
    autocomplete_fields = ()


@admin.register(DailyActivity)
class DailyActivityAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "date", "category", "duration_minutes")
    list_filter = ("category", "date")
    search_fields = ("title", "description")


@admin.register(ActivityImage)
class ActivityImageAdmin(admin.ModelAdmin):
    list_display = ("__str__", "user", "created_at")
    search_fields = ("caption", "description", "user__username")


@admin.register(ActivityFeed)
class ActivityFeedAdmin(admin.ModelAdmin):
    list_display = ("actor", "action", "message", "created_at")
    list_filter = ("action",)
    search_fields = ("message", "actor__username")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "kind", "title", "is_read", "is_dismissed", "created_at")
    list_filter = ("kind", "is_read", "is_dismissed")
    search_fields = ("title", "message")


@admin.register(TaskOccurrenceCompletion)
class TaskOccurrenceCompletionAdmin(admin.ModelAdmin):
    list_display = ("task", "occurrence_date", "completed_by", "created_at")
    search_fields = ("task__title",)
