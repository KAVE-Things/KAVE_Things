from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from .models import (
    ActivityImage,
    DailyActivity,
    Document,
    DocumentCategory,
    ScheduleEvent,
    Task,
    Todo,
    UserProfile,
    Work,
    WEEKDAY_CHOICES,
    WORK_REMINDER_OFFSETS,
)
from .validators import validate_document_upload, validate_upload_size


class StyledFormMixin:
    """Apply consistent Bootstrap classes and helpful input modes."""

    def _style_fields(self):
        for name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(widget, forms.CheckboxSelectMultiple):
                widget.attrs.setdefault("class", "weekday-checks")
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault("class", "form-select")
            else:
                widget.attrs.setdefault("class", "form-control")
            if name in {"description", "bio"}:
                widget.attrs.setdefault("rows", 3)
            if isinstance(widget, forms.TextInput) or isinstance(widget, forms.Textarea):
                widget.attrs.setdefault("autocomplete", "off")


class KaveAuthenticationForm(AuthenticationForm):
    remember_me = forms.BooleanField(
        required=False,
        initial=True,
        label="Keep me signed in on this device",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    error_messages = {
        "invalid_login": "Those credentials don't match a KAVE account. Please try again.",
        "inactive": "This account is not active. Please contact the administrator.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": "form-control", "autocomplete": "username", "autofocus": True,
             "placeholder": "Your username"}
        )
        self.fields["password"].widget.attrs.update(
            {"class": "form-control", "autocomplete": "current-password",
             "placeholder": "Your password"}
        )


class TaskForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Task
        fields = [
            "title",
            "description",
            "assigned_to",
            "category",
            "priority",
            "due_date",
            "due_time",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "What needs to be done?"}),
            "description": forms.Textarea(attrs={"placeholder": "Add any useful details…"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "due_time": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.filter(is_active=True).order_by("username")
        self.fields["assigned_to"].empty_label = "Both users"
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("due_time") and not cleaned.get("due_date"):
            self.add_error("due_date", "Choose a date when setting a deadline time.")
        return cleaned


class ScheduleForm(StyledFormMixin, forms.ModelForm):
    recurrence_weekdays = forms.MultipleChoiceField(
        choices=WEEKDAY_CHOICES,
        required=False,
        label="Repeat on",
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Task
        fields = [
            "title",
            "description",
            "assigned_to",
            "category",
            "priority",
            "due_date",
            "start_time",
            "end_time",
            "reminder_minutes",
            "recurrence",
            "recurrence_interval",
            "recurrence_end",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Morning workout"}),
            "description": forms.Textarea(attrs={"placeholder": "Notes, location or details…"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time", "step": "300"}),
            "end_time": forms.TimeInput(attrs={"type": "time", "step": "300"}),
            "recurrence_end": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.filter(is_active=True).order_by("username")
        self.fields["assigned_to"].empty_label = "Both users"
        self.fields["assigned_to"].required = False
        self.fields["due_date"].required = True
        self.fields["start_time"].required = True
        self.fields["end_time"].required = True
        self.fields["reminder_minutes"].required = False
        if self.instance and self.instance.pk:
            self.initial["recurrence_weekdays"] = [str(day) for day in self.instance.weekday_list]
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        due = cleaned.get("due_date")
        recurrence = cleaned.get("recurrence")
        weekdays = cleaned.get("recurrence_weekdays")
        recurrence_end = cleaned.get("recurrence_end")

        if start and end and end <= start:
            self.add_error("end_time", "End time must be after the start time.")
        if recurrence == "weekdays" and not weekdays:
            self.add_error("recurrence_weekdays", "Select at least one weekday.")
        if recurrence_end and due and recurrence_end < due:
            self.add_error("recurrence_end", "The repeat end date cannot be before the first date.")
        if recurrence == "none":
            cleaned["recurrence_weekdays"] = []
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        weekdays = self.cleaned_data.get("recurrence_weekdays") or []
        instance.recurrence_weekdays = ",".join(str(day) for day in weekdays)
        if instance.recurrence == "none":
            instance.recurrence_end = None
            instance.recurrence_interval = 1
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class ActivityForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = DailyActivity
        fields = ["title", "description", "date", "category", "duration_minutes"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Morning workout"}),
            "description": forms.Textarea(attrs={"placeholder": "How did it go?"}),
            "date": forms.DateInput(attrs={"type": "date"}),
            "duration_minutes": forms.NumberInput(attrs={"min": "1", "placeholder": "Optional"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial.setdefault("date", timezone.localdate())
        self._style_fields()


class ImageForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ActivityImage
        fields = ["image", "caption", "description"]
        widgets = {
            "image": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png,image/webp"}
            ),
            "caption": forms.TextInput(attrs={"placeholder": "Give this moment a title"}),
            "description": forms.Textarea(
                attrs={"placeholder": "Tell the story behind this activity…", "rows": 3}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["image"].required = True
        self.fields["image"].widget.attrs["multiple"] = True
        self._style_fields()

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not image:
            return image
        validate_upload_size(image, label="Image")
        valid_formats = {"JPEG", "PNG", "WEBP"}
        try:
            image.seek(0)
            with Image.open(image) as probe:
                image_format = probe.format
                probe.verify()
            image.seek(0)
        except (UnidentifiedImageError, OSError, ValueError):
            raise ValidationError("Upload a valid JPG, PNG or WEBP image.")
        if image_format not in valid_formats:
            raise ValidationError("Only JPG, JPEG, PNG and WEBP images are supported.")
        return image


class ImageEditForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ActivityImage
        fields = ["caption", "description"]
        widgets = {
            "caption": forms.TextInput(attrs={"placeholder": "Give this moment a title"}),
            "description": forms.Textarea(
                attrs={"placeholder": "Tell the story behind this activity…", "rows": 3}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class ProfileForm(StyledFormMixin, forms.ModelForm):
    email = forms.EmailField(required=False, label="Email address")

    class Meta:
        model = UserProfile
        fields = ["display_name", "bio", "avatar"]
        widgets = {
            "display_name": forms.TextInput(attrs={"placeholder": "Your display name"}),
            "bio": forms.Textarea(attrs={"placeholder": "A short note about you…", "rows": 3}),
            "avatar": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["avatar"].required = False
        self.fields["email"].initial = self.instance.user.email
        self._style_fields()

    def clean_email(self):
        email = self.cleaned_data.get("email")
        if email:
            if User.objects.exclude(pk=self.instance.user_id).filter(email__iexact=email).exists():
                raise ValidationError("That email is already used by the other KAVE account.")
        return email

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if avatar:
            validate_upload_size(avatar)
            try:
                avatar.seek(0)
                with Image.open(avatar) as probe:
                    if probe.format not in {"JPEG", "PNG", "WEBP"}:
                        raise ValidationError("Use a JPG, PNG or WEBP image.")
                    probe.verify()
                avatar.seek(0)
            except ValidationError:
                raise
            except Exception:
                raise ValidationError("Upload a valid image file.")
        return avatar

    def save(self, commit=True):
        profile = super().save(commit=False)
        profile.user.email = self.cleaned_data.get("email", "")
        if commit:
            profile.user.save(update_fields=["email"])
            profile.save()
        return profile


# ---------------------------------------------------------------------------
# Todo Lists module
# ---------------------------------------------------------------------------
class TodoForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Todo
        fields = ["title", "description", "todo_type", "due_date", "priority"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "What needs doing?"}),
            "description": forms.Textarea(attrs={"placeholder": "Optional details…", "rows": 3}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["due_date"].required = False
        self._style_fields()


# ---------------------------------------------------------------------------
# My Works module
# ---------------------------------------------------------------------------
class WorkForm(StyledFormMixin, forms.ModelForm):
    reminder_offsets = forms.MultipleChoiceField(
        choices=WORK_REMINDER_OFFSETS,
        required=False,
        label="Remind me",
        help_text="Choose when to be reminded before the deadline. Reminders continue until the work is completed or the deadline passes.",
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Work
        fields = [
            "title",
            "description",
            "start_date",
            "due_date",
            "due_time",
            "priority",
            "status",
            "progress_percentage",
            "reminder_offsets",
            "is_shared",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Complete Project Documentation"}),
            "description": forms.Textarea(attrs={"placeholder": "Notes, links or next steps…", "rows": 3}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "due_time": forms.TimeInput(attrs={"type": "time"}),
            "progress_percentage": forms.NumberInput(attrs={"min": "0", "max": "100", "step": "5"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["due_date"].required = False
        self.fields["due_time"].required = False
        self.fields["progress_percentage"].initial = self.instance.progress_percentage or 0
        if self.instance and self.instance.pk:
            self.initial["reminder_offsets"] = self.instance.offset_list
        else:
            self.initial.setdefault("reminder_offsets", ["1d", "6h", "1h", "30m", "10m", "due"])
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("due_time") and not cleaned.get("due_date"):
            self.add_error("due_date", "Choose a deadline date when setting a time.")
        progress = cleaned.get("progress_percentage")
        if progress is not None and progress > 100:
            self.add_error("progress_percentage", "Progress must be between 0 and 100.")
        status = cleaned.get("status")
        if status == "completed":
            cleaned["progress_percentage"] = 100
        return cleaned

    def save(self, commit=True):
        work = super().save(commit=False)
        offsets = self.cleaned_data.get("reminder_offsets") or []
        # Preserve the canonical order used by the model.
        work.reminder_offsets = ",".join(
            code for code, _label in WORK_REMINDER_OFFSETS if code in offsets
        )
        if commit:
            work.save()
            work.sync_reminders()
        return work


# ---------------------------------------------------------------------------
# Schedule module
# ---------------------------------------------------------------------------
class ScheduleEventForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ScheduleEvent
        fields = [
            "title",
            "description",
            "event_date",
            "start_time",
            "end_time",
            "reminder_at",
            "reminder_minutes_before",
            "repeat_type",
            "repeat_interval",
            "is_shared",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Team sync"}),
            "description": forms.Textarea(attrs={"placeholder": "Location, agenda or notes…", "rows": 3}),
            "event_date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time", "step": "300"}),
            "end_time": forms.TimeInput(attrs={"type": "time", "step": "300"}),
            "reminder_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reminder_at"].required = False
        self.fields["reminder_at"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
        ]
        self.fields["reminder_minutes_before"].required = False
        self.fields["reminder_minutes_before"].empty_label = "No relative reminder"
        self.fields["start_time"].required = False
        self.fields["end_time"].required = False
        self.fields["repeat_interval"].initial = self.instance.repeat_interval or 1
        if self.instance and self.instance.pk and self.instance.reminder_at:
            local = timezone.localtime(self.instance.reminder_at)
            self.initial["reminder_at"] = local.strftime("%Y-%m-%dT%H:%M")
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        if start and end and end <= start:
            self.add_error("end_time", "End time must be after the start time.")
        if cleaned.get("repeat_type") != "custom":
            cleaned["repeat_interval"] = 1
        return cleaned

    def clean_reminder_at(self):
        value = self.cleaned_data.get("reminder_at")
        if value and timezone.is_naive(value):
            return timezone.make_aware(value)
        return value

    def save(self, commit=True):
        event = super().save(commit=False)
        if commit:
            event.save()
            event.sync_reminders()
        return event


class DocumentCategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = DocumentCategory
        fields = ["name"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Property Documents"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class DocumentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Document
        fields = [
            "title",
            "category",
            "description",
            "file",
            "expiry_date",
            "expiry_reminder_enabled",
            "expiry_reminder_days",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Document title"}),
            "description": forms.Textarea(attrs={"placeholder": "Notes about this document…", "rows": 3}),
            "file": forms.FileInput(
                attrs={
                    "accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png,.txt",
                }
            ),
            "expiry_date": forms.DateInput(attrs={"type": "date"}),
            "expiry_reminder_days": forms.NumberInput(attrs={"min": "1", "max": "365"}),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = DocumentCategory.objects.filter(
            models.Q(owner__isnull=True) | models.Q(owner=self.user)
        ).order_by("owner_id", "name")
        self.fields["file"].required = not self.instance.pk
        self.fields["expiry_date"].required = False
        self.fields["description"].required = False
        self.fields["expiry_reminder_days"].required = False
        if self.instance.pk:
            self.fields["file"].widget.attrs.pop("multiple", None)
        else:
            self.fields["file"].widget.attrs["multiple"] = True
        self._style_fields()

    def clean_file(self):
        upload = self.cleaned_data.get("file")
        if upload:
            validate_document_upload(upload)
        return upload

    def clean(self):
        cleaned = super().clean()
        expiry_date = cleaned.get("expiry_date")
        reminder_days = cleaned.get("expiry_reminder_days")
        if expiry_date and reminder_days is not None and reminder_days > 365:
            self.add_error("expiry_reminder_days", "Choose a reminder window of 365 days or less.")
        return cleaned


class ShareAccessForm(forms.Form):
    recipient = forms.ChoiceField(label="Share with")
    permission_level = forms.ChoiceField(
        choices=(("view_only", "View Only"), ("shared", "Shared")),
        label="Permission",
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        users = User.objects.filter(is_active=True).exclude(pk=user.pk).order_by("username")
        choices = [(str(item.pk), item.profile.name) for item in users]
        if choices:
            choices.insert(0, ("both", "Both authorized users"))
        self.fields["recipient"].choices = choices
