import mimetypes
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .forms import (
    ActivityForm,
    ImageEditForm,
    ImageForm,
    KaveAuthenticationForm,
    ProfileForm,
    ScheduleForm,
    TaskForm,
)
from .models import (
    ActivityFeed,
    ActivityImage,
    DailyActivity,
    Notification,
    Task,
    TaskOccurrenceCompletion,
    UserProfile,
    log_feed,
)
from .utils import (
    conflict_warning,
    dashboard_context,
    day_events,
    month_context,
    parse_date,
    week_context,
)


@method_decorator(never_cache, name="dispatch")
class KaveLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = KaveAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.cleaned_data.get("remember_me"):
            self.request.session.set_expiry(60 * 60 * 24 * 30)
        else:
            self.request.session.set_expiry(0)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = "Sign in"
        return context


@require_POST
@login_required
def logout_view(request):
    auth_logout(request)
    messages.success(request, "You have been signed out safely.")
    return redirect("login")


@login_required
def dashboard(request):
    context = dashboard_context(request.user)
    hour = timezone.localtime().hour
    context["hero_period"] = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    context["page_title"] = "Dashboard"
    context["active_page"] = "dashboard"
    return render(request, "dashboard.html", context)


# ---------------------------------------------------------------------------
# Tasks / shared to-do list
# ---------------------------------------------------------------------------
def _filtered_tasks(request, queryset):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    priority = request.GET.get("priority", "")
    category = request.GET.get("category", "")
    assignee = request.GET.get("assignee", "")

    if query:
        queryset = queryset.filter(Q(title__icontains=query) | Q(description__icontains=query))
    if status == "pending":
        queryset = queryset.filter(is_completed=False)
    elif status == "completed":
        queryset = queryset.filter(is_completed=True)
    if priority in {"low", "medium", "high"}:
        queryset = queryset.filter(priority=priority)
    if category:
        queryset = queryset.filter(category=category)
    if assignee == "both":
        queryset = queryset.filter(assigned_to__isnull=True)
    elif assignee.isdigit():
        queryset = queryset.filter(assigned_to_id=int(assignee))
    return queryset, {
        "q": query,
        "status": status,
        "priority": priority,
        "category": category,
        "assignee": assignee,
    }


@login_required
def task_list(request, mode="shared"):
    mode = request.GET.get("mode", mode)
    base = Task.objects.select_related("assigned_to", "assigned_to__profile", "created_by", "created_by__profile")
    if mode == "mine":
        base = base.for_user(request.user)
    filtered, filters = _filtered_tasks(request, base)
    pending = list(filtered.filter(is_completed=False))
    completed = list(filtered.filter(is_completed=True))
    total = base.count()
    completed_count = base.filter(is_completed=True).count()
    pending_count = total - completed_count
    progress = round((completed_count / total) * 100) if total else 0
    context = {
        "mode": mode,
        "page_title": "My Tasks" if mode == "mine" else "Shared To-Do List",
        "active_page": "my_tasks" if mode == "mine" else "tasks",
        "pending_tasks": pending,
        "completed_tasks": completed,
        "total_tasks": total,
        "completed_count": completed_count,
        "pending_count": pending_count,
        "progress": progress,
        "filters": filters,
        "users": User.objects.filter(is_active=True).order_by("username"),
        "today": timezone.localdate(),
        "task_list_url": task_list,
    }
    return render(request, "tasks/task_list.html", context)


@login_required
def task_create(request):
    initial = {}
    if request.GET.get("date"):
        initial["due_date"] = parse_date(request.GET.get("date"))
    form = TaskForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        task.created_by = request.user
        task.save()
        log_feed(
            request.user,
            "task_created",
            f"created task “{task.title}”",
            "task",
            task.id,
            reverse("task_list"),
        )
        messages.success(request, "Task added to the shared list.")
        return redirect("task_list")
    return render(
        request,
        "tasks/task_form.html",
        {
            "form": form,
            "page_title": "Add Task",
            "active_page": "tasks",
            "is_schedule": False,
        },
    )


@login_required
def task_edit(request, pk):
    task = get_object_or_404(Task, pk=pk)
    form = TaskForm(request.POST or None, instance=task, user=request.user)
    if request.method == "POST" and form.is_valid():
        task = form.save()
        log_feed(
            request.user,
            "task_updated",
            f"updated task “{task.title}”",
            "task",
            task.id,
            reverse("task_list"),
        )
        messages.success(request, "Task updated.")
        return redirect("task_list")
    return render(
        request,
        "tasks/task_form.html",
        {
            "form": form,
            "task": task,
            "page_title": "Edit Task",
            "active_page": "tasks",
            "is_schedule": False,
        },
    )


@require_POST
@login_required
def task_delete(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if task.created_by_id != request.user.id and not request.user.is_staff:
        messages.error(request, "Only the person who created this task can delete it.")
        return redirect("task_list")
    title = task.title
    log_feed(
        request.user,
        "task_deleted",
        f"deleted task “{title}”",
        "task",
        task.id,
        reverse("task_list"),
    )
    task.delete()
    messages.success(request, "Task deleted.")
    return redirect("task_list")


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


def _task_stats():
    total = Task.objects.count()
    completed = Task.objects.filter(is_completed=True).count()
    return {
        "total": total,
        "completed": completed,
        "pending": total - completed,
        "progress": round((completed / total) * 100) if total else 0,
    }


@require_POST
@login_required
def task_toggle(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if task.is_completed:
        task.reopen()
        action = "task_reopened"
        message = f"reopened task “{task.title}”"
    else:
        task.mark_completed(request.user)
        action = "task_completed"
        message = f"completed task “{task.title}”"
        Notification.objects.filter(task=task, is_dismissed=False).update(is_read=True)
    log_feed(request.user, action, message, "task", task.id, reverse("task_list"))
    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "completed": task.is_completed,
                "task_id": task.id,
                "stats": _task_stats(),
            }
        )
    return redirect(request.POST.get("next") or "task_list")


# ---------------------------------------------------------------------------
# Daily activities
# ---------------------------------------------------------------------------
@login_required
def activity_list(request):
    scope = request.GET.get("scope", "all")
    activities = DailyActivity.objects.select_related("user", "user__profile")
    if scope == "mine":
        activities = activities.filter(user=request.user)
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    activity_date = request.GET.get("date", "")
    if query:
        activities = activities.filter(Q(title__icontains=query) | Q(description__icontains=query))
    if category:
        activities = activities.filter(category=category)
    if activity_date:
        activities = activities.filter(date=parse_date(activity_date))
    activities = list(activities.order_by("date", "-created_at"))
    context = {
        "activities": activities,
        "scope": scope,
        "q": query,
        "category": category,
        "date_filter": activity_date,
        "page_title": "Daily Activities",
        "active_page": "activities",
        "total_minutes": sum(item.duration_minutes or 0 for item in activities),
    }
    return render(request, "activities/activity_list.html", context)


@login_required
def activity_create(request):
    initial = {"date": parse_date(request.GET.get("date"))} if request.GET.get("date") else {}
    form = ActivityForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        activity = form.save(commit=False)
        activity.user = request.user
        activity.save()
        log_feed(
            request.user,
            "activity_created",
            f"logged “{activity.title}” on {activity.date:%d %b}",
            "activity",
            activity.id,
            reverse("activity_list"),
        )
        messages.success(request, "Activity logged.")
        return redirect("activity_list")
    return render(
        request,
        "activities/activity_form.html",
        {
            "form": form,
            "page_title": "Log Activity",
            "active_page": "activities",
        },
    )


@login_required
def activity_edit(request, pk):
    activity = get_object_or_404(DailyActivity, pk=pk)
    if activity.user_id != request.user.id and not request.user.is_staff:
        messages.error(request, "You can only edit your own activities.")
        return redirect("activity_list")
    form = ActivityForm(request.POST or None, instance=activity)
    if request.method == "POST" and form.is_valid():
        activity = form.save()
        log_feed(
            request.user,
            "activity_updated",
            f"updated activity “{activity.title}”",
            "activity",
            activity.id,
            reverse("activity_list"),
        )
        messages.success(request, "Activity updated.")
        return redirect("activity_list")
    return render(
        request,
        "activities/activity_form.html",
        {
            "form": form,
            "activity": activity,
            "page_title": "Edit Activity",
            "active_page": "activities",
        },
    )


@require_POST
@login_required
def activity_delete(request, pk):
    activity = get_object_or_404(DailyActivity, pk=pk)
    if activity.user_id != request.user.id and not request.user.is_staff:
        messages.error(request, "You can only delete your own activities.")
        return redirect("activity_list")
    title = activity.title
    log_feed(
        request.user,
        "activity_deleted",
        f"deleted activity “{title}”",
        "activity",
        activity.id,
        reverse("activity_list"),
    )
    activity.delete()
    messages.success(request, "Activity deleted.")
    return redirect("activity_list")


# ---------------------------------------------------------------------------
# Gallery
# ---------------------------------------------------------------------------
@login_required
def gallery(request):
    scope = request.GET.get("scope", "mine")
    query = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "newest")
    if scope not in {"mine", "shared"}:
        scope = "mine"

    images = ActivityImage.objects.select_related("user", "user__profile")
    if scope == "mine":
        images = images.filter(user=request.user)
    else:
        images = images.filter(
            shared_access__recipient=request.user,
            shared_access__is_active=True,
        ).distinct()
    if query:
        images = images.filter(
            Q(caption__icontains=query) | Q(description__icontains=query)
        )
    if sort == "oldest":
        images = images.order_by("created_at")
    elif sort == "name":
        images = images.order_by("caption")
    else:
        images = images.order_by("-created_at")
    paginator = Paginator(images, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {
        "page_obj": page_obj,
        "images": page_obj.object_list,
        "scope": scope,
        "q": query,
        "sort": sort,
        "page_title": "Image Gallery",
        "active_page": "gallery",
        "total_images": images.count(),
        "mine_count": ActivityImage.objects.filter(user=request.user).count(),
        "shared_count": ActivityImage.objects.filter(
            shared_access__recipient=request.user,
            shared_access__is_active=True,
        ).distinct().count(),
    }
    return render(request, "gallery/gallery.html", context)


@login_required
def image_upload(request):
    form = ImageForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        uploads = request.FILES.getlist("images")
        captions = request.POST.getlist("captions")
        created = []
        errors = []
        for index, upload in enumerate(uploads):
            caption = captions[index].strip() if index < len(captions) else ""
            if not caption:
                caption = Path(upload.name).stem
            upload_form = ImageForm(
                {
                    "caption": caption,
                    "description": request.POST.get("description", ""),
                },
                {"image": upload},
            )
            if not upload_form.is_valid():
                errors.append({"filename": upload.name, "errors": upload_form.errors.get_json_data()})
                continue
            image = upload_form.save(commit=False)
            image.user = request.user
            image.save()
            log_feed(
                request.user,
                "image_uploaded",
                f"shared a new photo{f' – “{image.caption}”' if image.caption else ''}",
                "image",
                image.id,
                reverse("gallery"),
            )
            created.append({"id": image.pk, "caption": image.caption})
        status = 207 if created and errors else 201 if created else 400
        return JsonResponse({"created": created, "errors": errors}, status=status)

    if request.method == "POST" and form.is_valid():
        image = form.save(commit=False)
        image.user = request.user
        image.save()
        log_feed(
            request.user,
            "image_uploaded",
            f"shared a new photo{f' – “{image.caption}”' if image.caption else ''}",
            "image",
            image.id,
            reverse("gallery"),
        )
        messages.success(request, "Your photo is now in the shared gallery.")
        return redirect("gallery")
    return render(
        request,
        "gallery/upload.html",
        {
            "form": form,
            "page_title": "Post an Image",
            "active_page": "gallery",
        },
    )


@login_required
def image_detail(request, pk):
    image = get_object_or_404(ActivityImage.objects.select_related("user", "user__profile"), pk=pk)
    if not image.user_can_view(request.user):
        raise Http404("Image not found.")
    return render(
        request,
        "gallery/detail.html",
        {
            "image": image,
            "is_owner": image.user_id == request.user.id,
            "can_download": image.user_can_download(request.user),
            "page_title": image.caption or "Activity Image",
            "active_page": "gallery",
        },
    )


@require_POST
@login_required
def image_delete(request, pk):
    image = get_object_or_404(ActivityImage, pk=pk, user=request.user)
    caption = image.caption
    log_feed(
        request.user,
        "image_deleted",
        f"deleted a photo{f' – “{caption}”' if caption else ''}",
        "image",
        image.id,
        reverse("gallery"),
    )
    image.delete()
    messages.success(request, "Photo removed.")
    return redirect("gallery")


@login_required
def image_edit(request, pk):
    image = get_object_or_404(ActivityImage, pk=pk, user=request.user)
    form = ImageEditForm(request.POST or None, instance=image)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Photo details updated.")
        return redirect("image_detail", pk=image.pk)
    return render(
        request,
        "gallery/edit.html",
        {
            "form": form,
            "image": image,
            "page_title": "Edit Photo",
            "active_page": "gallery",
        },
    )


def _image_file_response(image, *, download):
    try:
        file_handle = image.image.open("rb")
    except (OSError, ValueError):
        raise Http404("Image file not found.")
    content_type = mimetypes.guess_type(image.image.name)[0] or "application/octet-stream"
    filename = image.image.name.rsplit("/", 1)[-1]
    return FileResponse(
        file_handle,
        as_attachment=download,
        filename=filename,
        content_type=content_type,
    )


@login_required
def image_preview(request, pk):
    image = get_object_or_404(ActivityImage, pk=pk)
    if not image.user_can_view(request.user):
        raise Http404("Image not found.")
    return _image_file_response(image, download=False)


@login_required
def image_thumbnail(request, pk):
    image = get_object_or_404(ActivityImage, pk=pk)
    if not image.user_can_view(request.user):
        raise Http404("Image not found.")
    if image.thumbnail:
        try:
            file_handle = image.thumbnail.open("rb")
        except (OSError, ValueError):
            raise Http404("Thumbnail not found.")
        return FileResponse(
            file_handle,
            filename=image.thumbnail.name.rsplit("/", 1)[-1],
            content_type="image/jpeg",
        )
    return _image_file_response(image, download=False)


@login_required
def image_download(request, pk):
    image = get_object_or_404(ActivityImage, pk=pk)
    if not image.user_can_download(request.user):
        raise Http404("Image not found.")
    return _image_file_response(image, download=True)


@login_required
def profile_avatar(request, pk):
    profile = get_object_or_404(UserProfile.objects.select_related("user"), user_id=pk)
    if not profile.avatar:
        raise Http404("Avatar not found.")
    try:
        file_handle = profile.avatar.open("rb")
    except (OSError, ValueError):
        raise Http404("Avatar file not found.")
    content_type = mimetypes.guess_type(profile.avatar.name)[0] or "application/octet-stream"
    return FileResponse(file_handle, filename=profile.avatar.name.rsplit("/", 1)[-1], content_type=content_type)


# ---------------------------------------------------------------------------
# Activity feed
# ---------------------------------------------------------------------------
@login_required
def activity_feed(request):
    feed = ActivityFeed.objects.select_related("actor", "actor__profile")
    paginator = Paginator(feed, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "feed/feed.html",
        {
            "page_obj": page_obj,
            "feed_items": page_obj.object_list,
            "page_title": "Activity Feed",
            "active_page": "feed",
        },
    )


# ---------------------------------------------------------------------------
# Scheduler / calendar / agenda
# ---------------------------------------------------------------------------
@login_required
def calendar_view(request):
    view_mode = request.GET.get("view", "month")
    if view_mode not in {"month", "week", "day"}:
        view_mode = "month"
    today = timezone.localdate()
    anchor = parse_date(request.GET.get("date"), today)
    if view_mode == "day":
        return redirect(f"{reverse('agenda')}?date={anchor.isoformat()}")

    if view_mode == "month":
        context = month_context(anchor)
    else:
        context = week_context(anchor)

    selected = parse_date(request.GET.get("selected"), anchor)
    if view_mode == "month" and not (context["first"] <= selected <= context["last"]):
        selected = anchor if anchor.month == context["anchor"].month else context["first"]
    if view_mode == "week" and not (context["start"] <= selected <= context["end"]):
        selected = context["start"]
    context.update(
        {
            "view_mode": view_mode,
            "selected": selected,
            "selected_events": day_events(selected),
            "page_title": "Schedule",
            "active_page": "schedule",
            "today": today,
            "week_headers": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        }
    )
    return render(request, "schedule/calendar.html", context)


@login_required
def agenda(request):
    selected = parse_date(request.GET.get("date"), timezone.localdate())
    events = day_events(selected)
    activities = DailyActivity.objects.filter(date=selected).select_related("user", "user__profile")
    completed = sum(1 for item in events if item["completed"])
    context = {
        "selected": selected,
        "events": events,
        "activities": activities,
        "completed_count": completed,
        "pending_count": len(events) - completed,
        "prev_date": selected - timedelta(days=1),
        "next_date": selected + timedelta(days=1),
        "page_title": "Daily Agenda",
        "active_page": "schedule",
        "today": timezone.localdate(),
    }
    return render(request, "schedule/agenda.html", context)


@login_required
def schedule_create(request):
    initial = {
        "due_date": parse_date(request.GET.get("date"), timezone.localdate()),
        "start_time": "09:00",
        "end_time": "10:00",
    }
    form = ScheduleForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        task.created_by = request.user
        task.save()
        log_feed(
            request.user,
            "schedule_created",
            f"scheduled “{task.title}” for {task.due_date:%d %b}",
            "task",
            task.id,
            f"{reverse('agenda')}?date={task.due_date.isoformat()}",
        )
        warning = conflict_warning(task)
        if warning:
            messages.warning(request, warning)
        messages.success(request, "Schedule added to the shared calendar.")
        return redirect(f"{reverse('agenda')}?date={task.due_date.isoformat()}")
    return render(
        request,
        "schedule/schedule_form.html",
        {
            "form": form,
            "page_title": "Add Schedule",
            "active_page": "schedule",
        },
    )


@login_required
def schedule_edit(request, pk):
    task = get_object_or_404(Task, pk=pk)
    form = ScheduleForm(request.POST or None, instance=task, user=request.user)
    if request.method == "POST" and form.is_valid():
        task = form.save()
        log_feed(
            request.user,
            "schedule_updated",
            f"updated schedule “{task.title}”",
            "task",
            task.id,
            f"{reverse('agenda')}?date={task.due_date.isoformat()}" if task.due_date else reverse("calendar"),
        )
        warning = conflict_warning(task)
        if warning:
            messages.warning(request, warning)
        messages.success(request, "Schedule updated for both users.")
        return redirect(f"{reverse('agenda')}?date={task.due_date.isoformat()}")
    return render(
        request,
        "schedule/schedule_form.html",
        {
            "form": form,
            "task": task,
            "page_title": "Edit Schedule",
            "active_page": "schedule",
        },
    )


@require_POST
@login_required
def occurrence_toggle(request):
    task = get_object_or_404(Task, pk=request.POST.get("task_id"))
    occurrence_date = parse_date(request.POST.get("date"), timezone.localdate())
    if not task.occurs_on(occurrence_date):
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": "This task does not occur on that date."}, status=400)
        messages.error(request, "That occurrence could not be found.")
        return redirect(f"{reverse('agenda')}?date={occurrence_date.isoformat()}")

    if task.is_recurring:
        completion = task.occurrence_completions.filter(occurrence_date=occurrence_date).first()
        if completion:
            completion.delete()
            completed = False
            action = "task_reopened"
            message = f"reopened “{task.title}” for {occurrence_date:%d %b}"
        else:
            TaskOccurrenceCompletion.objects.create(
                task=task,
                occurrence_date=occurrence_date,
                completed_by=request.user,
            )
            completed = True
            action = "task_completed"
            message = f"completed “{task.title}” for {occurrence_date:%d %b}"
    else:
        if task.is_completed:
            task.reopen()
            completed = False
            action = "task_reopened"
            message = f"reopened task “{task.title}”"
        else:
            task.mark_completed(request.user)
            completed = True
            action = "task_completed"
            message = f"completed task “{task.title}”"

    if completed:
        Notification.objects.filter(
            task=task, occurrence_date__in=[occurrence_date, None], is_dismissed=False
        ).update(is_read=True)
    log_feed(
        request.user,
        action,
        message,
        "task",
        task.id,
        f"{reverse('agenda')}?date={occurrence_date.isoformat()}",
    )
    if _wants_json(request):
        return JsonResponse({"ok": True, "completed": completed, "task_id": task.id})
    return redirect(f"{reverse('agenda')}?date={occurrence_date.isoformat()}")


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
@login_required
def notifications(request):
    items = Notification.objects.filter(user=request.user, is_dismissed=False).select_related("task")
    return render(
        request,
        "notifications/notification_list.html",
        {
            "notifications": items,
            "page_title": "Notifications",
            "active_page": "notifications",
        },
    )


@require_POST
@login_required
def notification_read(request, pk):
    item = get_object_or_404(Notification, pk=pk, user=request.user)
    item.is_read = True
    item.save(update_fields=["is_read"])
    return redirect(request.POST.get("next") or "notifications")


@require_POST
@login_required
def notification_read_all(request):
    Notification.objects.filter(user=request.user, is_read=False, is_dismissed=False).update(is_read=True)
    messages.success(request, "All notifications marked as read.")
    return redirect(request.POST.get("next") or "notifications")


@require_POST
@login_required
def notification_dismiss(request, pk):
    item = get_object_or_404(Notification, pk=pk, user=request.user)
    item.is_dismissed = True
    item.is_read = True
    item.save(update_fields=["is_dismissed", "is_read"])
    if _wants_json(request):
        return JsonResponse({"ok": True})
    return redirect(request.POST.get("next") or "notifications")


# ---------------------------------------------------------------------------
# Profile / PWA
# ---------------------------------------------------------------------------
@login_required
def profile(request):
    profile_obj = request.user.profile
    form = ProfileForm(request.POST or None, request.FILES or None, instance=profile_obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("profile")
    completed = request.user.completed_tasks.count()
    context = {
        "form": form,
        "profile": profile_obj,
        "stats": profile_obj.stats(),
        "completed": completed,
        "page_title": "Profile",
        "active_page": "profile",
    }
    return render(request, "profile/profile.html", context)


def offline(request):
    return render(request, "offline.html")


def service_worker(request):
    path = Path(settings.BASE_DIR) / "static" / "sw.js"
    if not path.exists():
        raise Http404("Service worker not found")
    response = FileResponse(path.open("rb"), content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response
