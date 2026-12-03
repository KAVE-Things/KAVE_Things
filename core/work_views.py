"""My Works module: personal work items with deadlines, filters and reminders."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import WorkForm
from .models import Notification, Work, WorkReminder


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


@login_required
def work_list(request):
    status_filter = request.GET.get("status", "")
    priority_filter = request.GET.get("priority", "")
    query = request.GET.get("q", "").strip()

    works = Work.objects.filter(user=request.user)
    if query:
        works = works.filter(Q(title__icontains=query) | Q(description__icontains=query))
    if status_filter in {"not_started", "in_progress", "on_hold", "completed"}:
        works = works.filter(status=status_filter)
    if priority_filter in {"low", "medium", "high", "critical"}:
        works = works.filter(priority=priority_filter)

    all_works = Work.objects.filter(user=request.user)
    pending = all_works.exclude(status="completed")
    completed = all_works.filter(status="completed")
    today = timezone.localdate()

    upcoming = list(
        pending.filter(due_date__gte=today).order_by("due_date", "due_time")[:6]
    )
    overdue = list([work for work in pending if work.is_overdue][:6])

    context = {
        "works": list(works.order_by("due_date", "-created_at")),
        "status_filter": status_filter,
        "priority_filter": priority_filter,
        "q": query,
        "pending_count": pending.count(),
        "completed_count": completed.count(),
        "total_count": all_works.count(),
        "progress": (
            round((completed.count() / all_works.count()) * 100) if all_works.exists() else 0
        ),
        "upcoming_deadlines": upcoming,
        "overdue_works": overdue,
        "status_choices": Work._meta.get_field("status").choices,
        "priority_choices": Work._meta.get_field("priority").choices,
        "page_title": "My Works",
        "active_page": "works",
        "today": today,
    }
    return render(request, "works/work_list.html", context)


@login_required
def work_create(request):
    if request.method == "POST":
        form = WorkForm(request.POST)
        if form.is_valid():
            work = form.save(commit=False)
            work.user = request.user
            work.save()
            work.sync_reminders()
            messages.success(request, "Work item created. Reminders are scheduled.")
            return redirect("work_list")
    else:
        form = WorkForm()
    return render(
        request,
        "works/work_form.html",
        {"form": form, "page_title": "Add Work", "active_page": "works"},
    )


@login_required
def work_edit(request, pk):
    work = get_object_or_404(Work, pk=pk, user=request.user)
    if request.method == "POST":
        form = WorkForm(request.POST, instance=work)
        if form.is_valid():
            form.save()
            messages.success(request, "Work item updated.")
            return redirect("work_list")
    else:
        form = WorkForm(instance=work)
    return render(
        request,
        "works/work_form.html",
        {"form": form, "work": work, "page_title": "Edit Work", "active_page": "works"},
    )


@require_POST
@login_required
def work_delete(request, pk):
    work = get_object_or_404(Work, pk=pk, user=request.user)
    title = work.title
    # Deleting the work cascades to its reminders – cancelling them automatically.
    work.delete()
    Notification.objects.filter(
        notification_type="work", related_object_id=pk, is_dismissed=False
    ).update(is_read=True)
    messages.success(request, f"“{title}” deleted and its reminders cancelled.")
    if _wants_json(request):
        return JsonResponse({"ok": True})
    return redirect(request.POST.get("next") or "work_list")


@require_POST
@login_required
def work_status(request, pk):
    """Quick status/progress update from the list page (AJAX friendly)."""
    work = get_object_or_404(Work, pk=pk, user=request.user)
    status = request.POST.get("status", "")
    valid_statuses = {code for code, _label in Work._meta.get_field("status").choices}
    if status in valid_statuses:
        work.status = status
        if status == "completed":
            work.progress_percentage = 100
            work.cancel_reminders()
            Notification.objects.filter(
                notification_type="work", related_object_id=work.id, is_dismissed=False
            ).update(is_read=True)
        else:
            # Re-activate pending reminders when a completed work is reopened.
            work.reminders.filter(is_sent=False).update(is_active=True)
        work.save()
    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "status": work.status,
                "status_label": work.status_label,
                "progress": work.progress_percentage,
            }
        )
    return redirect(request.POST.get("next") or "work_list")
