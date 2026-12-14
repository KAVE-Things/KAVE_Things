from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.urls import reverse
from django.utils import timezone

from core.models import Document, Notification, ScheduleReminder, Task, Todo, Work, WorkReminder
from core.push import send_push

# Human phrases for each work reminder offset.
_OFFSET_PHRASES = {
    "1d": "in 1 day",
    "6h": "in 6 hours",
    "1h": "in 1 hour",
    "30m": "in 30 minutes",
    "10m": "in 10 minutes",
    "due": "now",
}


class Command(BaseCommand):
    help = (
        "Create in-app reminder and overdue notifications and deliver them via "
        "Web Push when configured. Run this from a PythonAnywhere scheduled "
        "task every 5 minutes; the browser does not need to be open."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--lookback-hours",
            type=int,
            default=getattr(settings, "REMINDER_LOOKBACK_HOURS", 24),
            help="How far back to catch up after downtime (default: 24).",
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        now = timezone.localtime()
        lookback = timedelta(hours=max(1, options["lookback_hours"]))
        dry_run = options["dry_run"]

        created_count = 0
        created_count += self._send_task_reminders(now, lookback, dry_run)
        created_count += self._send_todo_reminders(now, lookback, dry_run)
        created_count += self._send_work_reminders(now, lookback, dry_run)
        created_count += self._send_event_reminders(now, lookback, dry_run)
        created_count += self._send_work_overdue(now, lookback, dry_run)
        created_count += self._send_document_expiry(now, lookback, dry_run)

        verb = "Would create" if dry_run else "Created"
        self.stdout.write(
            self.style.SUCCESS(
                f"{verb} {created_count} notification(s) at {now:%d %b %Y %H:%M}."
            )
        )

    # ------------------------------------------------------------------
    # Legacy Task reminders (calendar/agenda module)
    # ------------------------------------------------------------------
    def _send_task_reminders(self, now, lookback, dry_run):
        created = 0
        start_day = (now - lookback).date()
        end_day = (now + timedelta(days=2)).date()

        tasks = (
            Task.objects.filter(is_completed=False, due_date__isnull=False, due_date__lte=end_day)
            .select_related("assigned_to")
        )

        for task in tasks:
            users = self._target_users(task)
            if not users:
                continue
            for occurrence_date in task.occurrences_between(start_day, end_day):
                if task.occurrence_completions.filter(occurrence_date=occurrence_date).exists():
                    continue
                event_time = task.start_time or task.due_time
                if not event_time:
                    # No exact time: only create an overdue notification after
                    # the day is over.
                    day_end = timezone.make_aware(datetime.combine(occurrence_date, time(23, 59)))
                    if now > day_end and now - day_end <= lookback:
                        for user in users:
                            if self._create_overdue(task, occurrence_date, user, now, dry_run):
                                created += 1
                    continue

                event_start = timezone.make_aware(datetime.combine(occurrence_date, event_time))
                if task.reminder_minutes is not None:
                    reminder_at = event_start - timedelta(minutes=task.reminder_minutes)
                    if reminder_at <= now < event_start and reminder_at >= now - lookback:
                        for user in users:
                            if self._create_reminder(task, occurrence_date, user, event_start, dry_run):
                                created += 1

                if event_start <= now and now - event_start <= lookback:
                    for user in users:
                        if self._create_overdue(task, occurrence_date, user, now, dry_run):
                            created += 1
        return created

    def _target_users(self, task):
        if task.assigned_to_id:
            return [task.assigned_to] if task.assigned_to and task.assigned_to.is_active else []
        return list(User.objects.filter(is_active=True))

    def _create_reminder(self, task, occurrence_date, user, event_start, dry_run):
        key = f"reminder:{task.id}:{occurrence_date.isoformat()}:{user.id}"
        message = f"{task.title} starts at {event_start:%I:%M %p}."
        if task.reminder_minutes:
            message = f"{task.title} starts in {task.reminder_minutes} minutes ({event_start:%I:%M %p})."
        return self._create(
            key,
            user,
            task,
            "reminder",
            "Upcoming schedule",
            message,
            occurrence_date,
            dry_run,
        )

    def _create_overdue(self, task, occurrence_date, user, now, dry_run):
        key = f"overdue:{task.id}:{occurrence_date.isoformat()}:{user.id}"
        return self._create(
            key,
            user,
            task,
            "overdue",
            "Task overdue",
            f"“{task.title}” is overdue. Tap to review the schedule.",
            occurrence_date,
            dry_run,
        )

    def _create(self, key, user, task, kind, title, message, occurrence_date, dry_run):
        return self._notify(
            key=key,
            user=user,
            title=title,
            message=message,
            dry_run=dry_run,
            kind=kind,
            notification_type="task",
            task=task,
            related_id=task.id,
            occurrence_date=occurrence_date,
            url=f"{reverse('agenda')}?date={occurrence_date.isoformat()}",
        )

    # ------------------------------------------------------------------
    # Todo Lists reminders (due today / overdue)
    # ------------------------------------------------------------------
    def _send_todo_reminders(self, now, lookback, dry_run):
        created = 0
        today = now.date()
        todos = Todo.objects.filter(
            is_completed=False, due_date__isnull=False, due_date__lte=today
        ).select_related("user")

        for todo in todos:
            if todo.due_date < today:
                # Only nudge recently overdue todos, same window as works.
                if today - todo.due_date > timedelta(days=max(1, lookback.days)):
                    continue
                kind = "overdue"
                title = "Todo overdue"
                message = f"“{todo.title}” was due {todo.due_date:%d %b %Y}."
                key_base = f"todo-overdue:{todo.id}"
            else:
                kind = "reminder"
                title = "Todo due today"
                message = f"“{todo.title}” is due today ({todo.due_date:%d %b %Y})."
                key_base = f"todo-due:{todo.id}"

            # Individual todos notify only their creator; shared todos notify
            # everyone who can see them.
            if todo.is_shared:
                users = list(User.objects.filter(is_active=True))
            else:
                users = [todo.user] if todo.user.is_active else []

            for user in users:
                if self._notify(
                    key=f"{key_base}:{user.id}",
                    user=user,
                    title=title,
                    message=message,
                    dry_run=dry_run,
                    kind=kind,
                    notification_type="todo",
                    related_id=todo.id,
                    occurrence_date=todo.due_date,
                    url=f"{reverse('todo_list')}?tab={'shared' if todo.is_shared else 'my'}",
                ):
                    created += 1
        return created

    # ------------------------------------------------------------------
    # My Works reminders (WorkReminder rows, 1d/6h/1h/30m/10m/at-due)
    # ------------------------------------------------------------------
    def _send_work_reminders(self, now, lookback, dry_run):
        created = 0
        window_start = now - lookback
        reminders = (
            WorkReminder.objects.filter(
                is_active=True,
                is_sent=False,
                reminder_at__lte=now,
                reminder_at__gte=window_start,
            )
            .select_related("work", "work__user")
            .order_by("reminder_at")
        )
        for reminder in reminders:
            work = reminder.work
            # Completion (or a deleted/inactive user) cancels the reminder.
            if work.status == "completed":
                reminder.is_active = False
                if not dry_run:
                    reminder.save(update_fields=["is_active"])
                continue
            if not work.user.is_active:
                continue

            phrase = _OFFSET_PHRASES.get(reminder.reminder_type, "soon")
            if reminder.reminder_type == "due":
                title = "Work due now"
                message = f"“{work.title}” is due now ({work.due_label})."
            else:
                title = f"Work reminder · {reminder.offset_label}"
                message = f"“{work.title}” is due {phrase} ({work.due_label})."

            # Individual works notify only their owner; shared works notify
            # everyone who can see them.
            if work.is_shared:
                recipients = list(User.objects.filter(is_active=True))
            else:
                recipients = [work.user]

            for user in recipients:
                key = f"notif:wr:{reminder.id}:{reminder.snooze_count}"
                if user.id != work.user_id:
                    key = f"{key}:{user.id}"
                if self._notify(
                    key=key,
                    user=user,
                    title=title,
                    message=message,
                    dry_run=dry_run,
                    kind="reminder",
                    notification_type="work",
                    related_id=work.id,
                    reminder_ref=f"wr:{reminder.id}",
                    scheduled_at=reminder.reminder_at,
                    occurrence_date=work.due_date,
                    url=reverse("work_edit", args=[work.id]),
                ):
                    created += 1
            if not dry_run:
                WorkReminder.objects.filter(pk=reminder.pk, is_sent=False).update(is_sent=True)
        return created

    # ------------------------------------------------------------------
    # Schedule event reminders (ScheduleReminder occurrence rows)
    # ------------------------------------------------------------------
    def _send_event_reminders(self, now, lookback, dry_run):
        created = 0
        window_start = now - lookback
        reminders = (
            ScheduleReminder.objects.filter(
                is_active=True,
                is_sent=False,
                reminder_at__lte=now,
                reminder_at__gte=window_start,
            )
            .select_related("event", "event__user")
            .order_by("reminder_at")
        )
        for reminder in reminders:
            event = reminder.event
            if not event.user.is_active:
                continue
            title = "Event reminder"
            message = (
                f"“{event.title}” on {reminder.occurrence_date:%a, %d %b} "
                f"({event.time_range})."
            )
            # Individual events notify only their owner; shared events notify
            # everyone who can see them.
            if event.is_shared:
                recipients = list(User.objects.filter(is_active=True))
            else:
                recipients = [event.user]

            for user in recipients:
                key = f"notif:sr:{reminder.id}:{reminder.snooze_count}"
                if user.id != event.user_id:
                    key = f"{key}:{user.id}"
                if self._notify(
                    key=key,
                    user=user,
                    title=title,
                    message=message,
                    dry_run=dry_run,
                    kind="reminder",
                    notification_type="schedule",
                    related_id=event.id,
                    reminder_ref=f"sr:{reminder.id}",
                    scheduled_at=reminder.reminder_at,
                    occurrence_date=reminder.occurrence_date,
                    url=reverse("event_edit", args=[event.id]),
                ):
                    created += 1
            if not dry_run:
                ScheduleReminder.objects.filter(pk=reminder.pk, is_sent=False).update(is_sent=True)
        return created

    # ------------------------------------------------------------------
    # One-time overdue nudge for works that passed their deadline
    # ------------------------------------------------------------------
    def _send_work_overdue(self, now, lookback, dry_run):
        created = 0
        works = Work.objects.filter(status__in=["not_started", "in_progress", "on_hold"]).select_related(
            "user"
        )
        for work in works:
            deadline = work.deadline
            if not deadline or deadline > now or now - deadline > lookback:
                continue
            if not work.user.is_active:
                continue
            if work.is_shared:
                recipients = list(User.objects.filter(is_active=True))
            else:
                recipients = [work.user]
            for user in recipients:
                key = f"work-overdue:{work.id}"
                if user.id != work.user_id:
                    key = f"{key}:{user.id}"
                if self._notify(
                    key=key,
                    user=user,
                    title="Work overdue",
                    message=f"“{work.title}” was due {work.due_label}. Update its status or progress.",
                    dry_run=dry_run,
                    kind="overdue",
                    notification_type="work",
                    related_id=work.id,
                    occurrence_date=work.due_date,
                    url=reverse("work_edit", args=[work.id]),
                ):
                    created += 1
        return created

    # ------------------------------------------------------------------
    # Document expiry reminders
    # ------------------------------------------------------------------
    def _send_document_expiry(self, now, lookback, dry_run):
        created = 0
        documents = Document.objects.filter(
            expiry_date__isnull=False,
            expiry_reminder_enabled=True,
            owner__is_active=True,
        ).select_related("owner")
        for document in documents:
            reminder_at = document.expiry_reminder_at
            if (
                not reminder_at
                or reminder_at > now
                or now - reminder_at > lookback
            ):
                continue
            if self._notify(
                key=f"document-expiry:{document.id}:{document.expiry_date.isoformat()}",
                user=document.owner,
                title="Document expiry reminder",
                message=(
                    f"“{document.title}” expires on "
                    f"{document.expiry_date:%d %b %Y}."
                ),
                dry_run=dry_run,
                kind="reminder",
                notification_type="system",
                related_id=document.id,
                scheduled_at=reminder_at,
                occurrence_date=document.expiry_date,
                url=reverse("document_detail", args=[document.id]),
            ):
                created += 1
        return created

    # ------------------------------------------------------------------
    # Shared notification writer (dedupe + push delivery status)
    # ------------------------------------------------------------------
    def _notify(
        self,
        *,
        key,
        user,
        title,
        message,
        dry_run,
        kind="reminder",
        notification_type="system",
        task=None,
        related_id=None,
        reminder_ref="",
        occurrence_date=None,
        scheduled_at=None,
        url="",
    ):
        if Notification.objects.filter(dedupe_key=key).exists():
            return False
        if dry_run:
            self.stdout.write(f"  [dry-run] {user.username}: {message}")
            return True

        notification = Notification.objects.create(
            user=user,
            task=task,
            kind=kind,
            notification_type=notification_type,
            related_object_id=related_id,
            reminder_ref=reminder_ref,
            title=title,
            message=message,
            occurrence_date=occurrence_date,
            scheduled_at=scheduled_at or timezone.now(),
            sent_at=timezone.now(),
            dedupe_key=key,
            url=url or reverse("notifications"),
        )
        # Try Web Push; the row keeps its history either way.
        status = send_push(user, title, message, url=notification.url, nid=notification.id)
        Notification.objects.filter(pk=notification.pk).update(delivery_status=status)
        return True
