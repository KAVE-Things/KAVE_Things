import calendar
from datetime import date, datetime, time, timedelta
from io import BytesIO

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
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


def document_upload_path(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return (
        f"documents/user_{instance.owner_id}/{timezone.now():%Y/%m}/"
        f"document_{timezone.now():%Y%m%d%H%M%S}_{instance.owner_id}.{extension}"
    )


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
            return reverse("profile_avatar", args=[self.user_id])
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
    shared_access = GenericRelation("SharedAccess", related_query_name="activity_image")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.caption or f"Image by {self.user.username}"

    def user_can_delete(self, user):
        return user.is_authenticated and self.user_id == user.id

    def user_can_view(self, user):
        return user.is_authenticated and (
            self.user_id == user.id
            or self.shared_access.filter(recipient=user, is_active=True).exists()
        )

    def user_can_download(self, user):
        return user.is_authenticated and (
            self.user_id == user.id
            or self.shared_access.filter(
                recipient=user,
                is_active=True,
                permission_level="shared",
            ).exists()
        )

    @property
    def thumbnail_url(self):
        if self.thumbnail:
            return reverse("image_thumbnail", args=[self.pk])
        if self.image:
            return reverse("image_preview", args=[self.pk])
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


class DocumentCategory(models.Model):
    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="document_categories",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["owner_id", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "name"],
                name="unique_document_category_owner_name",
            )
        ]

    def __str__(self):
        return self.name


class Document(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=200)
    category = models.ForeignKey(
        DocumentCategory,
        on_delete=models.PROTECT,
        related_name="documents",
    )
    description = models.TextField(max_length=2000, blank=True)
    file = models.FileField(
        upload_to=document_upload_path,
        validators=[FileExtensionValidator(["pdf", "doc", "docx", "jpg", "jpeg", "png", "txt"])],
    )
    file_type = models.CharField(max_length=10, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    original_filename = models.CharField(max_length=255, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    expiry_reminder_enabled = models.BooleanField(default=True)
    expiry_reminder_days = models.PositiveSmallIntegerField(
        default=30,
        validators=[MinValueValidator(1)],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    shared_access = GenericRelation("SharedAccess", related_query_name="document")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "category", "-created_at"]),
            models.Index(fields=["expiry_date"]),
        ]

    def __str__(self):
        return self.title

    @property
    def file_extension(self):
        return self.file_type or (self.file.name.rsplit(".", 1)[-1].lower() if "." in self.file.name else "")

    @property
    def file_size_label(self):
        size = self.file_size
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"

    @property
    def file_icon(self):
        return {
            "pdf": "bi-file-earmark-pdf",
            "doc": "bi-file-earmark-word",
            "docx": "bi-file-earmark-word",
            "jpg": "bi-file-earmark-image",
            "jpeg": "bi-file-earmark-image",
            "png": "bi-file-earmark-image",
            "txt": "bi-file-earmark-text",
        }.get(self.file_extension, "bi-file-earmark")

    @property
    def expiry_status(self):
        if not self.expiry_date:
            return "none"
        today = timezone.localdate()
        if self.expiry_date < today:
            return "expired"
        if self.expiry_date <= today + timedelta(days=self.expiry_reminder_days):
            return "upcoming"
        return "current"

    @property
    def expiry_reminder_at(self):
        if not self.expiry_date or not self.expiry_reminder_enabled:
            return None
        return timezone.make_aware(
            datetime.combine(
                self.expiry_date - timedelta(days=self.expiry_reminder_days),
                time(9, 0),
            )
        )

    def user_can_view(self, user):
        return user.is_authenticated and (
            self.owner_id == user.id
            or self.shared_access.filter(recipient=user, is_active=True).exists()
        )

    def user_can_download(self, user):
        return user.is_authenticated and (
            self.owner_id == user.id
            or self.shared_access.filter(
                recipient=user,
                is_active=True,
                permission_level="shared",
            ).exists()
        )

    def save(self, *args, **kwargs):
        if self.file:
            self.original_filename = self.original_filename or self.file.name.rsplit("/", 1)[-1]
            self.file_type = self.file.name.rsplit(".", 1)[-1].lower() if "." in self.file.name else ""
            self.file_size = self.file.size
        super().save(*args, **kwargs)
        if self.file:
            self.file.close()

    def delete(self, *args, **kwargs):
        file_name = self.file.name if self.file else ""
        storage = self.file.storage
        result = super().delete(*args, **kwargs)
        if file_name:
            try:
                storage.delete(file_name)
            except OSError:
                pass
        return result


def _check_constraint(check, name):
    """Build a CheckConstraint that works across Django versions.

    Newer Django (6.x, as pinned in requirements.txt) only accepts the
    ``condition`` kwarg; Django 4.2 only accepts ``check``. Try the new
    name first and fall back so the app runs on both.
    """
    try:
        return models.CheckConstraint(condition=check, name=name)
    except TypeError:
        return models.CheckConstraint(check=check, name=name)


class SharedAccess(models.Model):
    PERMISSION_CHOICES = [
        ("view_only", "View Only"),
        ("shared", "Shared"),
    ]

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="granted_shared_access")
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_shared_access")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")
    permission_level = models.CharField(
        max_length=12,
        choices=PERMISSION_CHOICES,
        default="view_only",
    )
    is_active = models.BooleanField(default=True)
    shared_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-shared_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "recipient", "content_type", "object_id"],
                name="unique_shared_content_recipient",
            ),
            _check_constraint(
                ~models.Q(owner=F("recipient")),
                "shared_access_owner_not_recipient",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient", "is_active", "content_type"]),
            models.Index(fields=["owner", "content_type", "object_id"]),
        ]

    def clean(self):
        super().clean()
        if self.content_object and self.content_object.owner_id != self.owner_id:
            raise models.ValidationError({"owner": "The owner must own the shared content."})
        if self.recipient_id == self.owner_id:
            raise models.ValidationError({"recipient": "A user cannot share content with themselves."})

    def __str__(self):
        return f"{self.owner.username} → {self.recipient.username}: {self.content_object}"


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
    TYPE_CHOICES = [
        ("task", "Task"),
        ("todo", "Todo"),
        ("work", "Work"),
        ("schedule", "Schedule"),
        ("system", "System"),
    ]
    DELIVERY_CHOICES = [
        ("in_app", "In-app only"),
        ("sent", "Push delivered"),
        ("failed", "Push failed"),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications")
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default="reminder")
    notification_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default="task")
    related_object_id = models.PositiveIntegerField(null=True, blank=True)
    reminder_ref = models.CharField(
        max_length=40, blank=True,
        help_text="Internal reference used to snooze the source reminder (e.g. wr:12).",
    )
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=300)
    url = models.CharField(max_length=300, blank=True)
    occurrence_date = models.DateField(null=True, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivery_status = models.CharField(max_length=12, choices=DELIVERY_CHOICES, default="in_app")
    dedupe_key = models.CharField(max_length=160, unique=True, null=True, blank=True)
    is_read = models.BooleanField(default=False)
    is_dismissed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["is_read", "-created_at"]
        indexes = [
            models.Index(fields=["user", "is_read", "is_dismissed"]),
            models.Index(fields=["notification_type", "related_object_id"]),
            models.Index(fields=["scheduled_at"]),
        ]

    def __str__(self):
        return self.title

    @property
    def icon(self):
        return {
            "reminder": "bi-alarm",
            "overdue": "bi-exclamation-triangle",
            "system": "bi-info-circle",
        }.get(self.kind, "bi-bell")

    @property
    def type_label(self):
        return dict(self.TYPE_CHOICES).get(self.notification_type, self.notification_type.title())

    @property
    def can_snooze(self):
        return bool(self.reminder_ref) and self.kind == "reminder"


# ---------------------------------------------------------------------------
# Todo Lists module
# ---------------------------------------------------------------------------
TODO_TYPE_CHOICES = [
    ("individual", "Individual"),
    ("shared", "Shared"),
]

WORK_PRIORITY_CHOICES = [
    ("low", "Low"),
    ("medium", "Medium"),
    ("high", "High"),
    ("critical", "Critical"),
]

WORK_STATUS_CHOICES = [
    ("not_started", "Not Started"),
    ("in_progress", "In Progress"),
    ("on_hold", "On Hold"),
    ("completed", "Completed"),
]

WORK_REMINDER_OFFSETS = [
    ("1d", "1 day before"),
    ("6h", "6 hours before"),
    ("1h", "1 hour before"),
    ("30m", "30 minutes before"),
    ("10m", "10 minutes before"),
    ("due", "At the due time"),
]

OFFSET_MINUTES = {"1d": 1440, "6h": 360, "1h": 60, "30m": 30, "10m": 10, "due": 0}

EVENT_REPEAT_CHOICES = [
    ("none", "Does not repeat"),
    ("daily", "Daily"),
    ("weekly", "Weekly"),
    ("monthly", "Monthly"),
    ("custom", "Custom"),
]

REMINDER_LEAD_CHOICES = [
    (0, "At start time"),
    (5, "5 minutes before"),
    (10, "10 minutes before"),
    (15, "15 minutes before"),
    (30, "30 minutes before"),
    (60, "1 hour before"),
    (120, "2 hours before"),
    (1440, "1 day before"),
]


class Todo(models.Model):
    """A single to-do item, either private to its creator or shared with both."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="todos")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    todo_type = models.CharField(max_length=12, choices=TODO_TYPE_CHOICES, default="individual")
    is_completed = models.BooleanField(default=False)
    completed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="completed_todos"
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default="medium")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["is_completed", "due_date", "-created_at"]
        indexes = [
            models.Index(fields=["user", "todo_type", "is_completed"]),
            models.Index(fields=["is_completed", "due_date"]),
        ]

    def __str__(self):
        return self.title

    @property
    def is_shared(self):
        return self.todo_type == "shared"

    @property
    def type_label(self):
        return dict(TODO_TYPE_CHOICES).get(self.todo_type, self.todo_type.title())

    @property
    def priority_label(self):
        return dict(PRIORITY_CHOICES).get(self.priority, self.priority.title())

    @property
    def is_overdue(self):
        return bool(
            not self.is_completed
            and self.due_date
            and self.due_date < timezone.localdate()
        )

    @staticmethod
    def visible_to(user):
        """Todos a user may see: everything they created plus every shared one."""
        return Todo.objects.filter(models.Q(user=user) | models.Q(todo_type="shared"))

    def can_edit(self, user):
        return self.user_id == user.id

    def can_complete(self, user):
        return self.user_id == user.id or self.is_shared

    def mark_completed(self, user):
        if not self.is_completed:
            self.is_completed = True
            self.completed_by = user
            self.completed_at = timezone.now()
            self.save(update_fields=["is_completed", "completed_by", "completed_at", "updated_at"])
            return True
        return False

    def reopen(self):
        if self.is_completed:
            self.is_completed = False
            self.completed_by = None
            self.completed_at = None
            self.save(update_fields=["is_completed", "completed_by", "completed_at", "updated_at"])
            return True
        return False


class Work(models.Model):
    """A personal work item with deadlines, progress and reminder policy."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="works")
    is_shared = models.BooleanField(
        default=False,
        verbose_name="Share with partner",
        help_text="Shared works are visible (and editable) by both members.",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    start_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    due_time = models.TimeField(null=True, blank=True)
    priority = models.CharField(max_length=10, choices=WORK_PRIORITY_CHOICES, default="medium")
    status = models.CharField(max_length=15, choices=WORK_STATUS_CHOICES, default="not_started")
    progress_percentage = models.PositiveSmallIntegerField(default=0)
    reminder_offsets = models.CharField(
        max_length=60,
        default="1d,6h,1h,30m,10m,due",
        help_text="Comma-separated reminder offsets before the deadline.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["due_date"]),
        ]

    def __str__(self):
        return self.title

    @classmethod
    def visible_to(cls, user):
        """Works a user may see: everything they own plus every shared one."""
        return cls.objects.filter(Q(user=user) | Q(is_shared=True))

    @property
    def priority_label(self):
        return dict(WORK_PRIORITY_CHOICES).get(self.priority, self.priority.title())

    @property
    def status_label(self):
        return dict(WORK_STATUS_CHOICES).get(self.status, self.status.replace("_", " ").title())

    @property
    def offset_list(self):
        return [item for item in self.reminder_offsets.split(",") if item in OFFSET_MINUTES]

    @property
    def deadline(self):
        """Aware datetime of the deadline, or None when no due date is set."""
        if not self.due_date:
            return None
        deadline = datetime.combine(self.due_date, self.due_time or time(23, 59))
        if timezone.is_naive(deadline):
            deadline = timezone.make_aware(deadline)
        return deadline

    @property
    def is_overdue(self):
        if self.status == "completed":
            return False
        deadline = self.deadline
        return bool(deadline and deadline < timezone.now())

    @property
    def is_completed(self):
        return self.status == "completed"

    @property
    def due_label(self):
        if not self.due_date:
            return "No deadline"
        label = self.due_date.strftime("%d %b %Y")
        if self.due_time:
            label += f" · {self.due_time.strftime('%I:%M %p').lstrip('0')}"
        return label

    def sync_reminders(self):
        """Rebuild pending reminder rows so they match the current offsets/deadline."""
        from django.db import transaction

        deadline = self.deadline
        with transaction.atomic():
            self.reminders.all().delete()
            if not deadline or self.status == "completed":
                return
            now = timezone.now()
            for offset in self.offset_list:
                reminder_at = deadline - timedelta(minutes=OFFSET_MINUTES[offset])
                # Skip offsets already in the past so nothing fires retroactively.
                if reminder_at < now:
                    continue
                WorkReminder.objects.create(
                    work=self,
                    reminder_at=reminder_at,
                    reminder_type=offset,
                    dedupe_key=f"wr:{self.id}:{offset}",
                )

    def cancel_reminders(self):
        self.reminders.filter(is_sent=False).update(is_active=False)


class WorkReminder(models.Model):
    """One scheduled nudge for a Work item; snoozable and deduplicated."""

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="reminders")
    reminder_at = models.DateTimeField()
    reminder_type = models.CharField(max_length=10, choices=WORK_REMINDER_OFFSETS, default="due")
    is_sent = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    snooze_count = models.PositiveSmallIntegerField(default=0)
    dedupe_key = models.CharField(max_length=80, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["reminder_at"]
        indexes = [
            models.Index(fields=["is_active", "is_sent", "reminder_at"]),
        ]

    def __str__(self):
        return f"{self.work_id} · {self.reminder_type} · {self.reminder_at:%d %b %H:%M}"

    @property
    def offset_label(self):
        return dict(WORK_REMINDER_OFFSETS).get(self.reminder_type, self.reminder_type)

    def snooze(self, minutes):
        """Push this reminder forward; a fresh notification will be created later."""
        self.reminder_at = timezone.now() + timedelta(minutes=minutes)
        self.is_sent = False
        self.is_active = True
        self.snooze_count += 1
        self.save(update_fields=["reminder_at", "is_sent", "is_active", "snooze_count"])


class ScheduleEvent(models.Model):
    """A personal calendar event on the Schedule page, independent of works."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="schedule_events")
    is_shared = models.BooleanField(
        default=False,
        verbose_name="Share with partner",
        help_text="Shared events appear on both members' schedules.",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    event_date = models.DateField(default=timezone.localdate)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    reminder_at = models.DateTimeField(
        null=True, blank=True,
        help_text="Exact date and time to be reminded (one-time events).",
    )
    reminder_minutes_before = models.PositiveSmallIntegerField(
        null=True, blank=True,
        choices=REMINDER_LEAD_CHOICES,
        help_text="Relative reminder used for this event and its repeats.",
    )
    repeat_type = models.CharField(max_length=10, choices=EVENT_REPEAT_CHOICES, default="none")
    repeat_interval = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Used with custom repeat: number of days between occurrences.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event_date", "start_time"]
        indexes = [
            models.Index(fields=["user", "event_date"]),
            models.Index(fields=["event_date"]),
        ]

    def __str__(self):
        return f"{self.title} · {self.event_date:%d %b %Y}"

    @classmethod
    def visible_to(cls, user):
        """Events a user may see: everything they own plus every shared one."""
        return cls.objects.filter(Q(user=user) | Q(is_shared=True))

    @property
    def is_recurring(self):
        return self.repeat_type != "none"

    @property
    def repeat_label(self):
        return dict(EVENT_REPEAT_CHOICES).get(self.repeat_type, self.repeat_type.title())

    @property
    def time_range(self):
        if self.start_time and self.end_time:
            return (
                f"{self.start_time.strftime('%I:%M %p').lstrip('0')} – "
                f"{self.end_time.strftime('%I:%M %p').lstrip('0')}"
            )
        if self.start_time:
            return self.start_time.strftime("%I:%M %p").lstrip("0")
        return "All day"

    @property
    def reminder_label(self):
        if self.reminder_at:
            return self.reminder_at.strftime("%d %b %Y · %I:%M %p").lstrip("0")
        if self.reminder_minutes_before is not None:
            return dict(REMINDER_LEAD_CHOICES).get(
                self.reminder_minutes_before, f"{self.reminder_minutes_before} min before"
            )
        return "No reminder"

    def occurs_on(self, day):
        if day is None or day < self.event_date:
            return False
        if self.repeat_type == "none":
            return day == self.event_date
        if self.repeat_type == "daily":
            return True
        if self.repeat_type == "weekly":
            return (day - self.event_date).days % 7 == 0
        if self.repeat_type == "monthly":
            return day.day == self.event_date.day
        if self.repeat_type == "custom":
            interval = max(1, self.repeat_interval or 1)
            return (day - self.event_date).days % interval == 0
        return False

    def occurrence_start(self, day):
        """Aware datetime when an occurrence starts on ``day``."""
        base = datetime.combine(day, self.start_time or time(0, 0))
        if timezone.is_naive(base):
            base = timezone.make_aware(base)
        return base

    def reminder_for(self, day):
        """Reminder datetime for an occurrence, or None when not configured."""
        if self.reminder_at and not self.is_recurring:
            return self.reminder_at
        if self.reminder_minutes_before is not None:
            return self.occurrence_start(day) - timedelta(minutes=self.reminder_minutes_before)
        return None

    def sync_reminders(self, horizon_days=30):
        """Materialise reminder rows for upcoming occurrences (deduplicated)."""
        from django.db import transaction

        with transaction.atomic():
            if not self.is_recurring:
                # One-time events keep a single row; drop stale future rows.
                self.reminders.all().delete()
            today = timezone.localdate()
            horizon = today + timedelta(days=horizon_days)
            day = max(today, self.event_date)
            guard = 0
            while day <= horizon and guard < 400:
                if self.occurs_on(day):
                    reminder_at = self.reminder_for(day)
                    if reminder_at and reminder_at > timezone.now() - timedelta(hours=1):
                        key = f"sr:{self.id}:{day.isoformat()}"
                        ScheduleReminder.objects.get_or_create(
                            dedupe_key=key,
                            defaults={
                                "event": self,
                                "occurrence_date": day,
                                "reminder_at": reminder_at,
                            },
                        )
                day += timedelta(days=1)
                guard += 1


class ScheduleReminder(models.Model):
    """A reminder attached to one occurrence of a ScheduleEvent."""

    event = models.ForeignKey(
        ScheduleEvent, on_delete=models.CASCADE, related_name="reminders"
    )
    occurrence_date = models.DateField()
    reminder_at = models.DateTimeField()
    reminder_type = models.CharField(max_length=20, default="lead")
    is_sent = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    snooze_count = models.PositiveSmallIntegerField(default=0)
    dedupe_key = models.CharField(max_length=80, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["reminder_at"]
        indexes = [
            models.Index(fields=["is_active", "is_sent", "reminder_at"]),
        ]

    def __str__(self):
        return f"{self.event_id} · {self.occurrence_date:%d %b} · {self.reminder_at:%H:%M}"

    def snooze(self, minutes):
        self.reminder_at = timezone.now() + timedelta(minutes=minutes)
        self.is_sent = False
        self.is_active = True
        self.snooze_count += 1
        self.save(update_fields=["reminder_at", "is_sent", "is_active", "snooze_count"])


class PushSubscription(models.Model):
    """A Web Push subscription for one browser/device of a user."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.TextField(unique=True)
    p256dh = models.CharField(max_length=128)
    auth = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["user"])]

    def __str__(self):
        return f"{self.user.username} · {self.endpoint[:48]}…"


def log_feed(actor, action, message, object_type="", object_id=None, target_url=""):
    return ActivityFeed.objects.create(
        actor=actor,
        action=action,
        message=message[:300],
        object_type=object_type,
        object_id=object_id,
        target_url=target_url[:300],
    )
