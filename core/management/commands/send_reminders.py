from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.urls import reverse
from django.utils import timezone

from core.models import Notification, Task


class Command(BaseCommand):
    help = (
        "Create in-app reminder and overdue notifications. Run this from a "
        "PythonAnywhere scheduled task every 5 minutes; the browser does not "
        "need to be open."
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
        start_day = (now - lookback).date()
        end_day = (now + timedelta(days=2)).date()
        created_count = 0
        skipped = 0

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
                            if self._create_overdue(task, occurrence_date, user, now, options["dry_run"]):
                                created_count += 1
                    continue

                event_start = timezone.make_aware(datetime.combine(occurrence_date, event_time))
                if task.reminder_minutes is not None:
                    reminder_at = event_start - timedelta(minutes=task.reminder_minutes)
                    if reminder_at <= now < event_start and reminder_at >= now - lookback:
                        for user in users:
                            if self._create_reminder(task, occurrence_date, user, event_start, options["dry_run"]):
                                created_count += 1
                    else:
                        skipped += 1

                if event_start <= now and now - event_start <= lookback:
                    for user in users:
                        if self._create_overdue(task, occurrence_date, user, now, options["dry_run"]):
                            created_count += 1

        verb = "Would create" if options["dry_run"] else "Created"
        self.stdout.write(
            self.style.SUCCESS(
                f"{verb} {created_count} notification(s) at {now:%d %b %Y %H:%M}."
            )
        )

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
        if Notification.objects.filter(dedupe_key=key).exists():
            return False
        if dry_run:
            self.stdout.write(f"  [dry-run] {user.username}: {message}")
            return True
        Notification.objects.create(
            user=user,
            task=task,
            kind=kind,
            title=title,
            message=message,
            occurrence_date=occurrence_date,
            dedupe_key=key,
            url=f"{reverse('agenda')}?date={occurrence_date.isoformat()}",
        )
        return True
