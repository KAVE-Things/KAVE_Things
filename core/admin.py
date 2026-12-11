from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from .models import (
    ActivityFeed,
    ActivityImage,
    DailyActivity,
    Document,
    DocumentCategory,
    Notification,
    PushSubscription,
    ScheduleEvent,
    ScheduleReminder,
    SharedAccess,
    Task,
    TaskOccurrenceCompletion,
    Todo,
    UserProfile,
    Work,
    WorkReminder,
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


@admin.register(DocumentCategory)
class DocumentCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "created_at")
    list_filter = ("owner",)
    search_fields = ("name",)


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "category", "file_type", "file_size", "expiry_date", "created_at")
    list_filter = ("category", "file_type", "expiry_date")
    search_fields = ("title", "description", "original_filename", "owner__username")
    date_hierarchy = "created_at"


@admin.register(SharedAccess)
class SharedAccessAdmin(admin.ModelAdmin):
    list_display = ("owner", "recipient", "content_type", "object_id", "permission_level", "is_active", "shared_at")
    list_filter = ("permission_level", "is_active", "content_type")
    search_fields = ("owner__username", "recipient__username")


@admin.register(ActivityFeed)
class ActivityFeedAdmin(admin.ModelAdmin):
    list_display = ("actor", "action", "message", "created_at")
    list_filter = ("action",)
    search_fields = ("message", "actor__username")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "kind", "notification_type", "title", "delivery_status", "is_read", "is_dismissed", "created_at")
    list_filter = ("kind", "notification_type", "delivery_status", "is_read", "is_dismissed")
    search_fields = ("title", "message")


@admin.register(TaskOccurrenceCompletion)
class TaskOccurrenceCompletionAdmin(admin.ModelAdmin):
    list_display = ("task", "occurrence_date", "completed_by", "created_at")
    search_fields = ("task__title",)


@admin.register(Todo)
class TodoAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "todo_type", "priority", "due_date", "is_completed", "created_at")
    list_filter = ("todo_type", "is_completed", "priority")
    search_fields = ("title", "description")
    date_hierarchy = "created_at"


class WorkReminderInline(admin.TabularInline):
    model = WorkReminder
    extra = 0
    readonly_fields = ("reminder_at", "reminder_type", "is_sent", "snooze_count", "dedupe_key")


@admin.register(Work)
class WorkAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "due_date", "due_time", "priority", "status", "progress_percentage")
    list_filter = ("status", "priority")
    search_fields = ("title", "description")
    date_hierarchy = "due_date"
    inlines = [WorkReminderInline]


@admin.register(WorkReminder)
class WorkReminderAdmin(admin.ModelAdmin):
    list_display = ("work", "reminder_at", "reminder_type", "is_sent", "is_active", "snooze_count")
    list_filter = ("reminder_type", "is_sent", "is_active")
    search_fields = ("work__title",)


class ScheduleReminderInline(admin.TabularInline):
    model = ScheduleReminder
    extra = 0
    readonly_fields = ("occurrence_date", "reminder_at", "is_sent", "snooze_count", "dedupe_key")


@admin.register(ScheduleEvent)
class ScheduleEventAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "event_date", "start_time", "repeat_type", "reminder_label")
    list_filter = ("repeat_type", "event_date")
    search_fields = ("title", "description")
    date_hierarchy = "event_date"
    inlines = [ScheduleReminderInline]


@admin.register(ScheduleReminder)
class ScheduleReminderAdmin(admin.ModelAdmin):
    list_display = ("event", "occurrence_date", "reminder_at", "is_sent", "is_active", "snooze_count")
    list_filter = ("is_sent", "is_active")
    search_fields = ("event__title",)


@admin.register(PushSubscription)
class PushSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at", "updated_at")
    search_fields = ("user__username", "endpoint")
