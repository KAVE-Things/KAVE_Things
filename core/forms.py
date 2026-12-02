from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from .models import (
    ActivityImage,
    DailyActivity,
    Task,
    UserProfile,
    WEEKDAY_CHOICES,
)
from .validators import validate_upload_size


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
                attrs={"accept": "image/jpeg,image/png,image/webp", "capture": "environment"}
            ),
            "caption": forms.TextInput(attrs={"placeholder": "Give this moment a title"}),
            "description": forms.Textarea(
                attrs={"placeholder": "Tell the story behind this activity…", "rows": 3}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["image"].required = True
        self._style_fields()

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not image:
            return image
        validate_upload_size(image)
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
