import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta

from django.contrib.auth.models import User
from django.db.models import Q
from django.utils import timezone

from .models import ActivityImage, DailyActivity, Task


def parse_date(value, default=None):
    if value:
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            pass
    return default or timezone.localdate()


def month_bounds(day):
    first = day.replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    return first, last


def shift_month(day, offset):
    month_index = day.year * 12 + (day.month - 1) + offset
    year, month = divmod(month_index, 12)
    month += 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def week_start(day):
    return day - timedelta(days=day.weekday())


def event_sort_key(event):
    task = event["task"]
    start = task.start_time or task.due_time
    if start is None:
        return datetime.max.time()
    return start


def events_for_range(start, end):
    """Return one virtual event per task occurrence in a date range.

    Recurring schedules are expanded on the fly. No duplicate task rows are
    created for recurring events.
    """
    tasks = (
        Task.objects.filter(due_date__isnull=False, due_date__lte=end)
        .filter(Q(recurrence_end__isnull=True) | Q(recurrence_end__gte=start))
        .select_related("assigned_to", "assigned_to__profile", "created_by", "completed_by")
    )
    task_list = list(tasks)
    task_ids = [task.id for task in task_list]
    completions = set()
    if task_ids:
        from .models import TaskOccurrenceCompletion
        completions = set(
            TaskOccurrenceCompletion.objects.filter(
                task_id__in=task_ids,
                occurrence_date__range=(start, end),
            ).values_list("task_id", "occurrence_date")
        )

    events = []
    for task in task_list:
        for occurrence_day in task.occurrences_between(start, end):
            completed = task.is_completed or (task.id, occurrence_day) in completions
            events.append(
                {
                    "task": task,
                    "date": occurrence_day,
                    "completed": completed,
                    "is_recurring": task.is_recurring,
                    "key": f"{task.id}-{occurrence_day.isoformat()}",
                }
            )
    events.sort(key=lambda item: (item["date"], event_sort_key(item), -_priority_rank(item["task"])))
    return events


def _priority_rank(task):
    return {"high": 3, "medium": 2, "low": 1}.get(task.priority, 0)


def group_events_by_date(events):
    grouped = defaultdict(list)
    for event in events:
        grouped[event["date"]].append(event)
    return grouped


def month_context(anchor):
    first, last = month_bounds(anchor)
    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(anchor.year, anchor.month)
    grid_start, grid_end = weeks[0][0], weeks[-1][-1]
    events = events_for_range(grid_start, grid_end)
    grouped = group_events_by_date(events)
    cells = []
    for week in weeks:
        row = []
        for day in week:
            row.append(
                {
                    "date": day,
                    "in_month": day.month == anchor.month,
                    "is_today": day == timezone.localdate(),
                    "events": grouped.get(day, []),
                }
            )
        cells.append(row)
    return {
        "anchor": anchor,
        "first": first,
        "last": last,
        "weeks": cells,
        "prev": shift_month(anchor, -1),
        "next": shift_month(anchor, 1),
    }


def week_context(anchor):
    start = week_start(anchor)
    end = start + timedelta(days=6)
    events = events_for_range(start, end)
    grouped = group_events_by_date(events)
    days = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        days.append(
            {
                "date": day,
                "is_today": day == timezone.localdate(),
                "events": grouped.get(day, []),
            }
        )
    return {
        "anchor": anchor,
        "start": start,
        "end": end,
        "days": days,
        "prev": start - timedelta(days=7),
        "next": start + timedelta(days=7),
    }


def day_events(day):
    return events_for_range(day, day)


def tasks_due_soon(start, end):
    return events_for_range(start, end)


def dashboard_context(user):
    today = timezone.localdate()
    tasks = Task.objects.all()
    total = tasks.count()
    completed = tasks.filter(is_completed=True).count()
    pending = total - completed
    progress = round((completed / total) * 100) if total else 0
    today_events = day_events(today)
    activities_today = DailyActivity.objects.filter(date=today).select_related("user", "user__profile")
    # Only images this member may actually open (own + actively shared) —
    # matches image_thumbnail/image_preview's user_can_view enforcement.
    recent_images = (
        ActivityImage.objects.filter(
            Q(user=user)
            | Q(shared_access__recipient=user, shared_access__is_active=True)
        )
        .select_related("user", "user__profile")
        .distinct()[:6]
    )
    from .models import (
        ActivityFeed,
        Notification,
        ScheduleEvent,
        ScheduleReminder,
        Todo,
        Work,
        WorkReminder,
    )

    recent_feed = ActivityFeed.objects.select_related("actor", "actor__profile")[:5]
    pending_tasks = Task.objects.pending().select_related("assigned_to", "assigned_to__profile")
    overdue = [task for task in pending_tasks if task.is_overdue][:6]
    reminders = Notification.objects.filter(
        user=user, is_read=False, is_dismissed=False
    ).select_related("task")[:5]
    upcoming_events = events_for_range(today, today + timedelta(days=7))
    upcoming_events = [event for event in upcoming_events if event["date"] > today or not event["completed"]][:6]

    # --- Todo Lists -------------------------------------------------------
    visible_todos = Todo.visible_to(user)
    todo_today_count = visible_todos.filter(due_date=today, is_completed=False).count()
    shared_todo_count = visible_todos.filter(todo_type="shared", is_completed=False).count()

    # --- My Works ---------------------------------------------------------
    works = Work.visible_to(user)
    works_pending = works.exclude(status="completed").count()
    works_completed = works.filter(status="completed").count()
    upcoming_deadlines = list(
        works.exclude(status="completed")
        .filter(due_date__gte=today)
        .order_by("due_date", "due_time")[:5]
    )
    overdue_works = [work for work in works.exclude(status="completed") if work.is_overdue][:5]

    # --- Schedule ---------------------------------------------------------
    schedule_today = list(
        ScheduleEvent.visible_to(user).filter(event_date=today).order_by("start_time")
    )
    upcoming_reminders = []
    now = timezone.now()
    work_reminders = (
        WorkReminder.objects.filter(
            Q(work__user=user) | Q(work__is_shared=True),
            is_active=True,
            is_sent=False,
            reminder_at__gte=now,
        )
        .select_related("work")
        .order_by("reminder_at")[:4]
    )
    for reminder in work_reminders:
        upcoming_reminders.append(
            {
                "when": reminder.reminder_at,
                "title": f"{reminder.work.title}",
                "label": f"{reminder.offset_label} · work",
                "url": "/works/",
            }
        )
    event_reminders = (
        ScheduleReminder.objects.filter(
            Q(event__user=user) | Q(event__is_shared=True),
            is_active=True,
            is_sent=False,
            reminder_at__gte=now,
        )
        .select_related("event")
        .order_by("reminder_at")[:4]
    )
    for reminder in event_reminders:
        upcoming_reminders.append(
            {
                "when": reminder.reminder_at,
                "title": reminder.event.title,
                "label": f"{reminder.reminder_at:%d %b %H:%M} · event",
                "url": "/schedule/",
            }
        )
    upcoming_reminders.sort(key=lambda item: item["when"])
    upcoming_reminders = upcoming_reminders[:5]

    return {
        "total_tasks": total,
        "completed_tasks": completed,
        "pending_tasks": pending,
        # Aliases used by dashboard.html hero/stat cards
        "completed_count": completed,
        "pending_count": pending,
        "progress": progress,
        "today_events": today_events,
        "today_activities": activities_today,
        "today_activity_count": activities_today.count(),
        "recent_images": recent_images,
        "recent_feed": recent_feed,
        "overdue_tasks": overdue,
        "reminders": reminders,
        "upcoming_events": upcoming_events,
        # New module stats
        "todo_today_count": todo_today_count,
        "shared_todo_count": shared_todo_count,
        "works_pending": works_pending,
        "works_completed": works_completed,
        "upcoming_deadlines": upcoming_deadlines,
        "overdue_works": overdue_works,
        "schedule_today": schedule_today,
        "upcoming_reminders": upcoming_reminders,
    }


def conflict_warning(task):
    """Return a human-readable warning when a schedule overlaps another one."""
    if not task.due_date or not task.start_time:
        return ""
    end = task.end_time
    candidates = Task.objects.filter(
        due_date=task.due_date, is_completed=False
    ).exclude(pk=task.pk).select_related("assigned_to")
    conflicts = []
    for other in candidates:
        if not other.start_time:
            continue
        other_end = other.end_time
        same_people = (
            task.assigned_to_id is None
            or other.assigned_to_id is None
            or task.assigned_to_id == other.assigned_to_id
        )
        if not same_people:
            continue
        if end:
            overlaps = task.start_time < (other_end or other.start_time) and (end > other.start_time)
        else:
            overlaps = task.start_time == other.start_time
        if overlaps:
            conflicts.append(other)
    if conflicts:
        names = ", ".join(item.title for item in conflicts[:3])
        return f"Heads up: this overlaps with {names}. Both schedules were kept."
    return ""
