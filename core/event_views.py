"""Schedule module: personal events with calendar, repeats and reminders."""
import calendar
from datetime import date, time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import ScheduleEventForm
from .models import Notification, ScheduleEvent

# Sort untimed events after everything else within a day.
_LATE_TIME = time(23, 59, 59)


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


def _parse_date(value, default=None):
    if value:
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            pass
    return default or timezone.localdate()


def _events_for_range(user, start, end):
    """Occurrence dicts for events the user can see within [start, end]."""
    events = ScheduleEvent.visible_to(user).filter(
        Q(event_date__lte=end)
        & (Q(repeat_type="none") | Q(repeat_type__in=["daily", "weekly", "monthly", "custom"]))
    )
    occurrences = []
    for event in events:
        day = max(start, event.event_date)
        guard = 0
        while day <= end and guard < 400:
            if event.occurs_on(day):
                occurrences.append({"event": event, "date": day})
            day += timedelta(days=1)
            guard += 1
    def _sort_key(item):
        event = item["event"]
        return (item["date"], event.start_time or event.end_time or _LATE_TIME)

    occurrences.sort(key=_sort_key)
    return occurrences


@login_required
def schedule_home(request):
    """The Schedule page: month calendar + upcoming reminders + past events."""
    anchor = _parse_date(request.GET.get("date"))
    first = anchor.replace(day=1)
    last = first + timedelta(days=calendar.monthrange(first.year, first.month)[1] - 1)
    grid_start = first - timedelta(days=first.weekday())
    grid_end = last + timedelta(days=6 - last.weekday())

    occurrences = _events_for_range(request.user, grid_start, grid_end)
    grouped = {}
    for item in occurrences:
        grouped.setdefault(item["date"], []).append(item["event"])

    weeks = []
    day = grid_start
    while day <= grid_end:
        weeks.append(
            {
                "date": day,
                "in_month": day.month == anchor.month,
                "is_today": day == timezone.localdate(),
                "events": grouped.get(day, []),
            }
        )
        day += timedelta(days=1)

    today = timezone.localdate()
    now = timezone.now()

    upcoming_reminders = list(
        ScheduleEvent.visible_to(request.user)
        .filter(reminders__is_active=True, reminders__is_sent=False)
        .select_related("user")
        .order_by("event_date", "start_time")[:8]
    )
    # Flatten with their next pending reminder for display.
    reminder_rows = []
    for event in upcoming_reminders:
        pending = event.reminders.filter(is_active=True, is_sent=False, reminder_at__gte=now).order_by(
            "reminder_at"
        ).first()
        if pending:
            reminder_rows.append({"event": event, "reminder": pending})

    today_events = list(
        _events_for_range(request.user, today, today)
    )
    past_events = list(
        ScheduleEvent.visible_to(request.user).filter(event_date__lt=today)
        .order_by("-event_date", "-start_time")[:10]
    )
    upcoming_events = list(
        ScheduleEvent.visible_to(request.user).filter(event_date__gte=today)
        .order_by("event_date", "start_time")[:10]
    )

    prev_month = (first - timedelta(days=1)).replace(day=1)
    next_month = (last + timedelta(days=1)).replace(day=1)

    context = {
        "anchor": anchor,
        "first": first,
        "last": last,
        "weeks": weeks,
        "week_headers": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "prev_month": prev_month,
        "next_month": next_month,
        "today": today,
        "today_events": today_events,
        "upcoming_reminders": reminder_rows,
        "upcoming_events": upcoming_events,
        "past_events": past_events,
        "page_title": "Schedule",
        "active_page": "schedule",
    }
    return render(request, "events/schedule.html", context)


@login_required
def event_create(request):
    initial = {}
    if request.GET.get("date"):
        initial["event_date"] = _parse_date(request.GET.get("date"))
    if request.method == "POST":
        form = ScheduleEventForm(request.POST)
        if form.is_valid():
            event = form.save(commit=False)
            event.user = request.user
            event.save()
            event.sync_reminders()
            messages.success(request, "Event added to your schedule.")
            return redirect(f"/schedule/?date={event.event_date.isoformat()}")
    else:
        form = ScheduleEventForm(initial=initial)
    return render(
        request,
        "events/event_form.html",
        {"form": form, "page_title": "Add Event", "active_page": "schedule"},
    )


@login_required
def event_edit(request, pk):
    # Owner or any member who can see a shared event may edit it.
    event = get_object_or_404(ScheduleEvent.visible_to(request.user), pk=pk)
    if request.method == "POST":
        form = ScheduleEventForm(request.POST, instance=event)
        if form.is_valid():
            form.save()
            messages.success(request, "Event updated.")
            return redirect(f"/schedule/?date={event.event_date.isoformat()}")
    else:
        form = ScheduleEventForm(instance=event)
    return render(
        request,
        "events/event_form.html",
        {"form": form, "event": event, "page_title": "Edit Event", "active_page": "schedule"},
    )


@require_POST
@login_required
def event_delete(request, pk):
    event = get_object_or_404(ScheduleEvent.visible_to(request.user), pk=pk)
    title = event.title
    # ScheduleReminder rows cascade with the event – reminders cancel automatically.
    event.delete()
    Notification.objects.filter(
        notification_type="schedule", related_object_id=pk, is_dismissed=False
    ).update(is_read=True)
    messages.success(request, f"“{title}” deleted and its reminders cancelled.")
    if _wants_json(request):
        return JsonResponse({"ok": True})
    return redirect(request.POST.get("next") or "/schedule/")
