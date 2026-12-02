import calendar
from datetime import date, datetime, time, timedelta
from io import BytesIO

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from PIL import Image, ImageOps


PRIORITY_CHOICES = [
    ("low", "Low"),
    ("medium", "Medium"),
    ("high", "High"),
]

CATEGORY_CHOICES = [
    ("personal", "Personal"),
    ("work", "Work"),
    ("study", "Study"),
    ("health", "Health & Fitness"),
    ("home", "Home"),
    ("routine", "Daily Routine"),
    ("other", "Other"),
]

RECURRENCE_CHOICES = [
    ("none", "Does not repeat"),
    ("daily", "Every day"),
    ("weekly", "Every week"),
    ("weekdays", "Selected weekdays"),
    ("monthly", "Every month"),
    ("custom", "Custom – every N days"),
]

WEEKDAY_CHOICES = [
    (0, "Mon"),
    (1, "Tue"),
    (2, "Wed"),
    (3, "Thu"),
    (4, "Fri"),
    (5, "Sat"),
    (6, "Sun"),
]

REMINDER_CHOICES = [
    (0, "At start time"),
    (5, "5 minutes before"),
    (10, "10 minutes before"),
    (15, "15 minutes before"),
    (30, "30 minutes before"),
    (60, "1 hour before"),
    (120, "2 hours before"),
    (1440, "1 day before"),
]

FEED_ACTIONS = [
    ("task_created", "Task created"),
    ("task_updated", "Task updated"),
    ("task_completed", "Task completed"),
    ("task_reopened", "Task reopened"),
    ("task_deleted", "Task deleted"),
    ("activity_created", "Activity logged"),
    ("activity_updated", "Activity updated"),
    ("activity_deleted", "Activity deleted"),
    ("image_uploaded", "Image uploaded"),
    ("image_deleted", "Image deleted"),
    ("schedule_created", "Schedule created"),
    ("schedule_updated", "Schedule updated"),
]


def avatar_upload_path(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    return f"avatars/user_{instance.user_id}_{timezone.now():%Y%m%d%H%M%S}.{extension}"


def image_upload_path(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    return f"activity_images/{timezone.now():%Y/%m}/kave_{timezone.now():%Y%m%d%H%M%S}_{instance.user_id}.{extension}"


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=80, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    avatar = models.ImageField(
        upload_to=avatar_upload_path,
        blank=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["user__username"]

    def __str__(self):
        return self.display_name or self.user.get_username()

    @property
    def name(self):
        return self.display_name or self.user.get_full_name() or self.user.username

    @property
    def initials(self):
        parts = self.name.replace("_", " ").split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return self.name[:2].upper()

    @property
    def avatar_url(self):
        if self.avatar:
            return self.avatar.url
        return ""

    def stats(self):
        return {
            "created": self.user.created_tasks.count(),
            "assigned": self.user.assigned_tasks.count(),
            "completed": self.user.completed_tasks.count(),
            "activities": self.user.activities.count(),
            "images": self.user.images.count(),
        }

    def save(self, *args, **kwargs):
        if not self.display_name:
            self.display_name = self.user.get_full_name() or self.user.username
        super().save(*args, **kwargs)


@receiver(post_save, sender=User)
def ensure_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)


class TaskQuerySet(models.QuerySet):
    def visible_to(self, user):
        return self

    def pending(self):
        return self.filter(is_completed=False)

    def completed(self):
        return self.filter(is_completed=True)

    def for_user(self, user):
        return self.filter(models.Q(assigned_to=user) | models.Q(assigned_to__isnull=True))

    def scheduled(self):
        return self.filter(due_date__isnull=False)


class Task(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="created_tasks"
    )
    assigned_to = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tasks",
        help_text="Leave blank to assign to both users.",
    )
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="personal")
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default="medium")
    due_date = models.DateField(null=True, blank=True)
    due_time = models.TimeField(null=True, blank=True, help_text="Optional deadline time.")
    start_time = models.TimeField(null=True, blank=True, help_text="Scheduled start time.")
    end_time = models.TimeField(null=True, blank=True, help_text="Scheduled end time.")
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="completed_tasks",
    )
    reminder_minutes = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        choices=REMINDER_CHOICES,
        help_text="Send an in-app reminder before the scheduled time.",
    )
    recurrence = models.CharField(
        max_length=20, choices=RECURRENCE_CHOICES, default="none"
    )
    recurrence_weekdays = models.CharField(
        max_length=20,
        blank=True,
        help_text="Comma-separated weekday numbers (0 = Monday).",
    )
    recurrence_interval = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Used with custom repeat: number of days between occurrences.",
    )
    recurrence_end = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TaskQuerySet.as_manager()

    class Meta:
        ordering = ["is_completed", "due_date", "-created_at"]
        indexes = [
            models.Index(fields=["due_date", "is_completed"]),
            models.Index(fields=["assigned_to", "is_completed"]),
        ]

    def __str__(self):
        return self.title

    @property
    def is_recurring(self):
        return self.recurrence != "none"

    @property
    def is_scheduled(self):
        return bool(self.start_time or self.end_time or self.due_time or self.due_date or self.recurrence != "none")

    @property
    def assigned_label(self):
        return self.assigned_to.profile.name if self.assigned_to else "Both users"

    @property
    def assigned_initials(self):
        return self.assigned_to.profile.initials if self.assigned_to else "K"

    @property
    def priority_label(self):
        return dict(PRIORITY_CHOICES).get(self.priority, self.priority.title())

    @property
    def category_label(self):
        return dict(CATEGORY_CHOICES).get(self.category, self.category.title())

    @property
    def category_icon(self):
        return {
            "personal": "bi-person-heart",
            "work": "bi-briefcase",
            "study": "bi-book",
            "health": "bi-heart-pulse",
            "home": "bi-house-heart",
            "routine": "bi-sunrise",
            "other": "bi-grid",
        }.get(self.category, "bi-grid")

    @property
    def recurrence_label(self):
        return self.recurrence_summary

    @property
    def recurrence_summary(self):
        if self.recurrence == "none":
            return "One-time"
        if self.recurrence == "daily":
            label = "Every day"
        elif self.recurrence == "weekly":
            label = f"Every {self.due_date.strftime('%A')}" if self.due_date else "Every week"
        elif self.recurrence == "weekdays":
            labels = [dict(WEEKDAY_CHOICES).get(day, "") for day in self.weekday_list]
            label = ", ".join(labels) if labels else "Selected weekdays"
        elif self.recurrence == "monthly":
            label = f"Monthly on day {self.due_date.day}" if self.due_date else "Every month"
        else:
            label = f"Every {self.recurrence_interval} day(s)"
        if self.recurrence_end:
            label += f" · until {self.recurrence_end:%d %b %Y}"
        return label

    @property
    def weekday_list(self):
        if not self.recurrence_weekdays:
            return []
        result = []
        for item in self.recurrence_weekdays.split(","):
            try:
                value = int(item)
            except (TypeError, ValueError):
                continue
            if 0 <= value <= 6 and value not in result:
                result.append(value)
        return result

    @property
    def time_range(self):
        if self.start_time and self.end_time:
            return f"{self.start_time.strftime('%I:%M %p').lstrip('0')} – {self.end_time.strftime('%I:%M %p').lstrip('0')}"
        if self.start_time:
            return self.start_time.strftime("%I:%M %p").lstrip("0")
        if self.due_time:
            return self.due_time.strftime("%I:%M %p").lstrip("0")
        return "All day"

    @property
    def is_overdue(self):
        if self.is_completed or not self.due_date:
            return False
        now = timezone.localtime()
        due_time = self.due_time or self.start_time or time(23, 59)
        due_at = timezone.make_aware(datetime.combine(self.due_date, due_time))
        return due_at < now

    @property
    def deadline_datetime(self):
        if not self.due_date:
            return None
        deadline = datetime.combine(self.due_date, self.due_time or self.start_time or time(23, 59))
        if timezone.is_naive(deadline):
            deadline = timezone.make_aware(deadline)
        return deadline

    def occurs_on(self, day):
        """Return True when this task has an occurrence on ``day``."""
        if day is None or not self.due_date or day < self.due_date:
            return False
        if self.recurrence_end and day > self.recurrence_end:
            return False
        if self.recurrence == "none":
            return day == self.due_date
        if self.recurrence == "daily":
            return True
        if self.recurrence == "weekly":
            return (day - self.due_date).days % 7 == 0
        if self.recurrence == "weekdays":
            weekdays = self.weekday_list or [self.due_date.weekday()]
            return day.weekday() in weekdays
        if self.recurrence == "monthly":
            return day.day == self.due_date.day
        if self.recurrence == "custom":
            interval = max(1, self.recurrence_interval or 1)
            return (day - self.due_date).days % interval == 0
        return False

    def occurrences_between(self, start, end):
        """Yield every occurrence date without creating duplicate database rows."""
        if not self.due_date:
            return
        if self.recurrence == "none":
            if start <= self.due_date <= end:
                yield self.due_date
            return
        current = max(start, self.due_date)
        # Never loop beyond a reasonable window even for malformed data.
        guard = 0
        while current <= end and guard < 800:
            if self.occurs_on(current):
                yield current
            current += timedelta(days=1)
            guard += 1

    def occurrence_completed_on(self, day):
        if self.is_completed:
            return True
        if not self.is_recurring:
            return False
        return self.occurrence_completions.filter(occurrence_date=day).exists()

    def completion_for(self, day):
        return self.occurrence_completions.filter(occurrence_date=day).first()

    def mark_completed(self, user):
        if not self.is_completed:
            self.is_completed = True
            self.completed_at = timezone.now()
            self.completed_by = user
            self.save(update_fields=["is_completed", "completed_at", "completed_by", "updated_at"])
            return True
        return False

    def reopen(self):
        if self.is_completed:
            self.is_completed = False
            self.completed_at = None
            self.completed_by = None
            self.save(update_fields=["is_completed", "completed_at", "completed_by", "updated_at"])
            return True
        return False

    def get_absolute_url(self):
        return reverse("agenda", query={"date": self.due_date.isoformat()}) if self.due_date else reverse("task_list")


class TaskOccurrenceCompletion(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="occurrence_completions")
    occurrence_date = models.DateField()
    completed_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="completed_occurrences")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurrence_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["task", "occurrence_date"], name="unique_task_occurrence"
            )
        ]

    def __str__(self):
        return f"{self.task} – {self.occurrence_date}"


class DailyActivity(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="activities")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    date = models.DateField(default=timezone.localdate)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="routine")
    duration_minutes = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        indexes = [models.Index(fields=["date", "user"])]

    def __str__(self):
        return f"{self.title} – {self.date}"

    @property
    def category_label(self):
        return dict(CATEGORY_CHOICES).get(self.category, self.category.title())

    @property
    def duration_label(self):
        if not self.duration_minutes:
            return ""
        hours, minutes = divmod(self.duration_minutes, 60)
        if hours and minutes:
            return f"{hours}h {minutes}m"
        if hours:
            return f"{hours}h"
        return f"{minutes}m"


class ActivityImage(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(
        upload_to=image_upload_path,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    thumbnail = models.ImageField(upload_to="activity_thumbnails/", blank=True, editable=False)
    caption = models.CharField(max_length=200, blank=True)
    description = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.caption or f"Image by {self.user.username}"

    def user_can_delete(self, user):
        return user.is_authenticated and (self.user_id == user.id or user.is_staff)

    @property
    def thumbnail_url(self):
        if self.thumbnail:
            return self.thumbnail.url
        if self.image:
            return self.image.url
        return ""

    def generate_thumbnail(self):
        if not self.image:
            return
        try:
            self.image.open()
            with Image.open(self.image) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                thumb = ImageOps.fit(image, (900, 900), method=Image.Resampling.LANCZOS)
                output = BytesIO()
                thumb.save(output, format="JPEG", quality=82, optimize=True)
                filename = f"kave_thumb_{timezone.now():%Y%m%d%H%M%S}_{self.user_id}.jpg"
                self.thumbnail.save(filename, ContentFile(output.getvalue()), save=False)
        except Exception:
            # The upload form already verifies the image; never break a save
            # because a thumbnail could not be generated.
            self.thumbnail = ""
        finally:
            try:
                self.image.close()
            except Exception:
                pass

    def save(self, *args, **kwargs):
        needs_thumbnail = bool(self.image) and (
            not self.pk or not self.thumbnail or "image" in (kwargs.get("update_fields") or [])
        )
        super().save(*args, **kwargs)
        if needs_thumbnail:
            self.generate_thumbnail()
            super().save(update_fields=["thumbnail"])

    def delete(self, *args, **kwargs):
        image_name = self.image.name if self.image else ""
        thumb_name = self.thumbnail.name if self.thumbnail else ""
        storage = self.image.storage
        result = super().delete(*args, **kwargs)
        for name in (image_name, thumb_name):
            if name:
                try:
                    storage.delete(name)
                except Exception:
                    pass
        return result


class ActivityFeed(models.Model):
    actor = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="feed_items"
    )
    action = models.CharField(max_length=30, choices=FEED_ACTIONS)
    message = models.CharField(max_length=300)
    object_type = models.CharField(max_length=40, blank=True)
    object_id = models.PositiveIntegerField(null=True, blank=True)
    target_url = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["-created_at"])]

    def __str__(self):
        return self.message

    @property
    def actor_name(self):
        if not self.actor:
            return "KAVE"
        return self.actor.profile.name

    @property
    def actor_initials(self):
        if not self.actor:
            return "K"
        return self.actor.profile.initials

    @property
    def icon(self):
        return {
            "task_created": "bi-plus-circle",
            "task_updated": "bi-pencil-square",
            "task_completed": "bi-check-circle",
            "task_reopened": "bi-arrow-counterclockwise",
            "task_deleted": "bi-trash3",
            "activity_created": "bi-activity",
            "activity_updated": "bi-pencil",
            "activity_deleted": "bi-trash3",
            "image_uploaded": "bi-image",
            "image_deleted": "bi-trash3",
            "schedule_created": "bi-calendar-plus",
            "schedule_updated": "bi-calendar-check",
        }.get(self.action, "bi-lightning-charge")


class Notification(models.Model):
    KIND_CHOICES = [
        ("reminder", "Reminder"),
        ("overdue", "Overdue"),
        ("system", "System"),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications")
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default="reminder")
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=300)
    url = models.CharField(max_length=300, blank=True)
    occurrence_date = models.DateField(null=True, blank=True)
    dedupe_key = models.CharField(max_length=160, unique=True, null=True, blank=True)
    is_read = models.BooleanField(default=False)
    is_dismissed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["is_read", "-created_at"]
        indexes = [models.Index(fields=["user", "is_read", "is_dismissed"])]

    def __str__(self):
        return self.title

    @property
    def icon(self):
        return {
            "reminder": "bi-alarm",
            "overdue": "bi-exclamation-triangle",
            "system": "bi-info-circle",
        }.get(self.kind, "bi-bell")


def log_feed(actor, action, message, object_type="", object_id=None, target_url=""):
    return ActivityFeed.objects.create(
        actor=actor,
        action=action,
        message=message[:300],
        object_type=object_type,
        object_id=object_id,
        target_url=target_url[:300],
    )
