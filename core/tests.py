from datetime import date, datetime, time, timedelta
import json
import tempfile

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from io import BytesIO

from core.models import (
    ActivityFeed,
    ActivityImage,
    DailyActivity,
    Document,
    DocumentCategory,
    Notification,
    PushSubscription,
    ScheduleEvent,
    ScheduleReminder,
    SharedAccess,
    Task,
    TaskOccurrenceCompletion,
    Todo,
    UserProfile,
    Work,
    WorkReminder,
)


def make_image_bytes(format="PNG"):
    image = Image.new("RGB", (40, 30), (152, 37, 152))
    output = BytesIO()
    image.save(output, format=format)
    return output.getvalue()


class AuthAndPwaTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def test_protected_pages_redirect_to_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_login_logout_and_remember_me(self):
        response = self.client.post(
            reverse("login"),
            {"username": "kave1", "password": "KaveThings#2026", "remember_me": "on"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "KAVE Things")
        response = self.client.post(reverse("logout"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Welcome back")

    def test_login_page_renders(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "KAVE Things")

    def test_offline_and_service_worker(self):
        self.assertEqual(self.client.get(reverse("offline")).status_code, 200)
        self.assertEqual(self.client.get(reverse("service_worker")).status_code, 200)
        response = self.client.get(reverse("gallery"))
        self.assertEqual(response.status_code, 302)


class TaskTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def login(self, username="kave1", password="KaveThings#2026"):
        response = self.client.post(reverse("login"), {"username": username, "password": password})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("dashboard"))
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        return response

    def test_shared_task_lists_and_toggle(self):
        self.login()
        response = self.client.post(
            reverse("task_create"),
            {
                "title": "Morning workout",
                "description": "30 minutes",
                "assigned_to": "",
                "category": "health",
                "priority": "high",
                "due_date": date.today().isoformat(),
                "due_time": time(6, 30).isoformat(),
            },
        )
        self.assertRedirects(response, reverse("task_list"))
        task = Task.objects.get(title="Morning workout")
        self.assertEqual(task.assigned_to, None)
        self.assertTrue(task.is_scheduled)
        self.assertEqual(task.category, "health")

        self.client.logout()
        self.login("kave2", "KaveThings#2027")
        shared = self.client.get(reverse("task_list"))
        self.assertEqual(shared.status_code, 200)
        self.assertContains(shared, "Morning workout")
        self.client.logout()

        self.login()
        response = self.client.post(
            reverse("task_toggle", args=[task.pk]),
            {"next": reverse("task_list")},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["completed"])
        self.assertEqual(data["stats"]["total"], 1)
        task.refresh_from_db()
        self.assertTrue(task.is_completed)

        self.client.logout()
        self.login("kave2", "KaveThings#2027")
        completed_page = self.client.get(reverse("task_list"))
        self.assertContains(completed_page, "Morning workout")
        self.client.logout()

    def test_task_search_filter_and_completion_sections(self):
        self.login()
        Task.objects.create(
            title="Read books",
            created_by=self.user1,
            assigned_to=self.user2,
            due_date=date.today(),
            priority="low",
            category="study",
        )
        Task.objects.create(
            title="Pay rent",
            created_by=self.user1,
            assigned_to=None,
            due_date=date.today(),
            priority="high",
            category="home",
            is_completed=True,
            completed_at=timezone.now(),
        )
        response = self.client.get(reverse("task_list") + "?q=books")
        self.assertContains(response, "Read books")
        self.assertNotContains(response, "Pay rent")

        response = self.client.get(reverse("task_list") + "?status=completed")
        self.assertContains(response, "Pay rent")


class ActivityTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def login(self):
        return self.client.post(reverse("login"), {"username": "kave1", "password": "KaveThings#2026"}, follow=True)

    def test_log_activity_and_edit_own(self):
        self.login()
        response = self.client.post(
            reverse("activity_create"),
            {"title": "Project work", "description": "API work", "date": date.today().isoformat(), "category": "work", "duration_minutes": 60},
        )
        self.assertRedirects(response, reverse("activity_list"))
        activity = DailyActivity.objects.get(title="Project work")
        self.assertEqual(activity.user, self.user1)
        response = self.client.post(
            reverse("activity_edit", args=[activity.pk]),
            {"title": "Project work", "description": "API and tests", "date": date.today().isoformat(), "category": "work", "duration_minutes": 90},
        )
        self.assertRedirects(response, reverse("activity_list"))
        activity.refresh_from_db()
        self.assertEqual(activity.duration_minutes, 90)
        self.client.post(reverse("activity_delete", args=[activity.pk]))


class GalleryTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def test_image_upload_validation_and_delete(self):
        self.client.force_login(self.user2)
        response = self.client.post(
            reverse("image_upload"),
            {"image": SimpleUploadedFile("bad.txt", b"not-an-image", content_type="text/plain"), "caption": "Bad"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertIn("image", response.context["form"].errors)

        image = ActivityImage(user=self.user2, caption="Morning workout")
        image.image.save("test.png", SimpleUploadedFile("test.png", make_image_bytes("PNG"), content_type="image/png"), save=True)
        self.assertTrue(image.thumbnail)

        response = self.client.post(
            reverse("image_upload"),
            {"image": SimpleUploadedFile("good.png", make_image_bytes("PNG"), content_type="image/png"), "caption": "Morning workout", "description": "Sunrise run"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ActivityImage.objects.filter(user=self.user2, caption="Morning workout").exists())

        image = ActivityImage.objects.filter(caption="Morning workout").first()
        response = self.client.post(reverse("image_delete", args=[image.pk]))
        self.assertRedirects(response, reverse("gallery"))
        self.assertFalse(ActivityImage.objects.filter(pk=image.pk).exists())


class SchedulerTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def login(self):
        return self.client.post(reverse("login"), {"username": "kave1", "password": "KaveThings#2026"}, follow=True)

    def test_recurring_calendar_and_occurrence_toggle(self):
        self.login()
        task = Task.objects.create(
            title="Study session",
            created_by=self.user1,
            assigned_to=self.user2,
            due_date=date.today(),
            start_time=time(19, 0),
            end_time=time(20, 30),
            priority="high",
            category="study",
            recurrence="daily",
        )
        response = self.client.get(reverse("calendar") + f"?view=month&date={date.today().isoformat()}")
        self.assertContains(response, "Study session")
        response = self.client.post(
            reverse("occurrence_toggle"),
            {"task_id": task.pk, "date": date.today().isoformat()},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["completed"])
        self.assertTrue(TaskOccurrenceCompletion.objects.filter(task=task, occurrence_date=date.today()).exists())

        response = self.client.post(
            reverse("occurrence_toggle"),
            {"task_id": task.pk, "date": date.today().isoformat()},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(TaskOccurrenceCompletion.objects.filter(task=task, occurrence_date=date.today()).exists())

    def test_schedule_conflict_warning(self):
        self.login()
        Task.objects.create(
            title="Workout",
            created_by=self.user1,
            assigned_to=None,
            due_date=date.today(),
            start_time=time(6, 0),
            end_time=time(7, 0),
            priority="medium",
            category="health",
        )
        task = Task(
            title="Running",
            created_by=self.user1,
            assigned_to=None,
            due_date=date.today(),
            start_time=time(6, 30),
            end_time=time(7, 30),
            priority="medium",
            category="health",
        )
        self.assertIn("overlaps", task.__class__ and __import__("core.utils", fromlist=["conflict_warning"]).conflict_warning(task))


class ReminderTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")
        from django.core.management import call_command
        from django.utils import timezone

        self.task = Task.objects.create(
            title="Morning meditation",
            created_by=self.user1,
            assigned_to=self.user2,
            due_date=timezone.localdate(),
            start_time=timezone.localtime() + timedelta(minutes=5),
            end_time=timezone.localtime() + timedelta(minutes=35),
            priority="medium",
            category="routine",
            reminder_minutes=5,
        )

    def test_reminder_command_creates_notification(self):
        from django.core.management import call_command
        from django.utils import timezone

        call_command("send_reminders")
        notification = Notification.objects.filter(task=self.task, kind="reminder").first()
        self.assertIsNotNone(notification)
        self.assertEqual(notification.user, self.user2)

        call_command("send_reminders", "--dry-run")
        self.assertEqual(Notification.objects.filter(task=self.task, kind="reminder").count(), 1)


class FeedTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def test_feed_action_logging(self):
        self.client.force_login(self.user1)
        feed = ActivityFeed.objects.create(actor=self.user2, action="task_completed", message="completed task “Morning workout”", object_type="task", object_id=1)
        response = self.client.get(reverse("activity_feed"))
        self.assertContains(response, "completed task")


class PageSmokeTests(TestCase):
    """Render every page for both authorised users to catch template mismatches."""

    PROTECTED_PAGES = [
        "dashboard",
        "task_list",
        "my_tasks",
        "task_create",
        "activity_list",
        "activity_create",
        "gallery",
        "image_upload",
        "document_list",
        "document_upload",
        "shared_with_me",
        "activity_feed",
        "calendar",
        "agenda",
        "schedule_create",
        "todo_list",
        "todo_create",
        "work_list",
        "work_create",
        "schedule",
        "event_create",
        "settings",
        "notifications",
        "profile",
    ]

    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def test_every_page_renders_for_both_users(self):
        for username, password in (
            ("kave1", "KaveThings#2026"),
            ("kave2", "KaveThings#2027"),
        ):
            self.client.force_login(User.objects.get(username=username))
            for name in self.PROTECTED_PAGES:
                with self.subTest(user=username, page=name):
                    response = self.client.get(reverse(name))
                    self.assertEqual(
                        response.status_code,
                        200,
                        f"{username} -> {name} returned {response.status_code}",
                    )

    def test_public_pages_render(self):
        for name in ("login", "offline", "service_worker"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class TodoTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def login(self, username="kave1", password="KaveThings#2026"):
        self.client.force_login(User.objects.get(username=username))

    def test_individual_todo_is_private_to_creator(self):
        self.login()
        response = self.client.post(
            reverse("todo_create"),
            {"title": "Secret plan", "todo_type": "individual", "priority": "high"},
        )
        self.assertEqual(response.status_code, 302)
        self.login("kave2", "KaveThings#2027")
        page = self.client.get(reverse("todo_list"))
        self.assertNotContains(page, "Secret plan")

    def test_shared_todo_visible_and_completable_by_both(self):
        self.login()
        self.client.post(
            reverse("todo_create"),
            {"title": "Buy groceries", "todo_type": "shared", "priority": "medium"},
        )
        todo = Todo.objects.get(title="Buy groceries")

        # The other member sees the shared todo and can complete it.
        self.login("kave2", "KaveThings#2027")
        page = self.client.get(reverse("todo_list") + "?tab=shared")
        self.assertContains(page, "Buy groceries")
        response = self.client.post(
            reverse("todo_toggle", args=[todo.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["completed"])
        todo.refresh_from_db()
        self.assertTrue(todo.is_completed)
        self.assertEqual(todo.completed_by, self.user2)

        # Creator sees it under Completed with the completer recorded.
        self.login()
        completed_page = self.client.get(reverse("todo_list") + "?tab=completed")
        self.assertContains(completed_page, "Buy groceries")
        self.assertContains(completed_page, "kave2")

    def test_toggle_returns_stats_and_reopens(self):
        self.login()
        self.client.post(
            reverse("todo_create"),
            {"title": "Stretch", "todo_type": "individual", "priority": "low"},
        )
        todo = Todo.objects.get(title="Stretch")
        response = self.client.post(
            reverse("todo_toggle", args=[todo.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        data = response.json()
        self.assertTrue(data["completed"])
        self.assertEqual(data["stats"]["completed_total"], 1)
        response = self.client.post(
            reverse("todo_toggle", args=[todo.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertFalse(response.json()["completed"])
        todo.refresh_from_db()
        self.assertFalse(todo.is_completed)

    def test_only_creator_can_delete_and_others_cannot_toggle_private(self):
        self.login()
        self.client.post(
            reverse("todo_create"),
            {"title": "Mine only", "todo_type": "individual", "priority": "medium"},
        )
        todo = Todo.objects.get(title="Mine only")

        self.login("kave2", "KaveThings#2027")
        response = self.client.post(
            reverse("todo_toggle", args=[todo.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 403)
        self.client.post(reverse("todo_delete", args=[todo.pk]))
        self.assertTrue(Todo.objects.filter(pk=todo.pk).exists())

        self.login()
        self.client.post(reverse("todo_delete", args=[todo.pk]))
        self.assertFalse(Todo.objects.filter(pk=todo.pk).exists())


class WorkTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def login(self, username="kave1"):
        self.client.force_login(User.objects.get(username=username))

    def _create_work(self, **overrides):
        defaults = {
            "title": "Ship report",
            "description": "Quarterly numbers",
            "start_date": timezone.localdate().isoformat(),
            "due_date": (timezone.localdate() + timedelta(days=3)).isoformat(),
            "due_time": "17:00",
            "priority": "high",
            "status": "in_progress",
            "progress_percentage": "40",
            "reminder_offsets": ["1d", "6h", "1h"],
        }
        defaults.update(overrides)
        return self.client.post(reverse("work_create"), defaults)

    def test_create_work_syncs_future_reminders(self):
        self.login()
        response = self._create_work()
        self.assertRedirects(response, reverse("work_list"))
        work = Work.objects.get(title="Ship report")
        self.assertEqual(work.offset_list, ["1d", "6h", "1h"])
        reminders = work.reminders.all()
        self.assertEqual(reminders.count(), 3)
        self.assertTrue(all(r.reminder_at > timezone.now() for r in reminders))
        self.assertTrue(all(r.is_active and not r.is_sent for r in reminders))

    def test_work_is_private_to_owner(self):
        self.login()
        self._create_work()
        self.login("kave2")
        page = self.client.get(reverse("work_list"))
        self.assertNotContains(page, "Ship report")
        work = Work.objects.get(title="Ship report")
        self.assertEqual(self.client.get(reverse("work_edit", args=[work.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("work_status", args=[work.pk]), {"status": "completed"}).status_code, 404)

    def test_status_and_priority_filters(self):
        self.login()
        self._create_work(title="Alpha task", priority="low", status="not_started")
        self._create_work(title="Beta task", priority="critical", status="completed", progress_percentage="100")
        page = self.client.get(reverse("work_list") + "?status=completed")
        titles = [work.title for work in page.context["works"]]
        self.assertIn("Beta task", titles)
        self.assertNotIn("Alpha task", titles)
        page = self.client.get(reverse("work_list") + "?priority=low")
        titles = [work.title for work in page.context["works"]]
        self.assertIn("Alpha task", titles)
        self.assertNotIn("Beta task", titles)

    def test_completing_work_cancels_reminders(self):
        self.login()
        self._create_work()
        work = Work.objects.get(title="Ship report")
        response = self.client.post(
            reverse("work_status", args=[work.pk]),
            {"status": "completed"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        work.refresh_from_db()
        self.assertEqual(work.progress_percentage, 100)
        self.assertTrue(all(not r.is_active for r in work.reminders.all()))

    def test_delete_work_cascades_reminders(self):
        self.login()
        self._create_work()
        work = Work.objects.get(title="Ship report")
        self.client.post(reverse("work_delete", args=[work.pk]))
        self.assertFalse(Work.objects.filter(pk=work.pk).exists())
        self.assertFalse(WorkReminder.objects.filter(work=work).exists())


class ScheduleModuleTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def login(self, username="kave1"):
        self.client.force_login(User.objects.get(username=username))

    def _create_event(self, **overrides):
        defaults = {
            "title": "Dentist appointment",
            "description": "Bring insurance card",
            "event_date": (timezone.localdate() + timedelta(days=2)).isoformat(),
            "start_time": "10:30",
            "end_time": "11:15",
            "reminder_minutes_before": "30",
            "repeat_type": "none",
            "repeat_interval": "1",
        }
        defaults.update(overrides)
        return self.client.post(reverse("event_create"), defaults)

    def test_event_page_and_create_with_reminder(self):
        self.login()
        response = self._create_event()
        self.assertEqual(response.status_code, 302)
        event = ScheduleEvent.objects.get(title="Dentist appointment")
        reminder = event.reminders.first()
        self.assertIsNotNone(reminder)
        self.assertTrue(reminder.is_active)
        self.assertEqual(reminder.dedupe_key, f"sr:{event.pk}:{event.event_date.isoformat()}")
        page = self.client.get(reverse("schedule"))
        self.assertContains(page, "Dentist appointment")

    def test_recurring_event_materialises_multiple_reminders(self):
        self.login()
        self._create_event(
            title="Daily standup",
            event_date=timezone.localdate().isoformat(),
            start_time="09:00",
            end_time="09:15",
            reminder_minutes_before="10",
            repeat_type="daily",
        )
        event = ScheduleEvent.objects.get(title="Daily standup")
        self.assertGreaterEqual(event.reminders.count(), 5)

    def test_delete_event_cascades_reminders(self):
        self.login()
        self._create_event()
        event = ScheduleEvent.objects.get(title="Dentist appointment")
        response = self.client.post(reverse("event_delete", args=[event.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ScheduleEvent.objects.filter(pk=event.pk).exists())
        self.assertFalse(ScheduleReminder.objects.filter(event=event).exists())

    def test_events_are_private_to_owner(self):
        self.login()
        self._create_event()
        self.login("kave2")
        page = self.client.get(reverse("schedule"))
        self.assertNotContains(page, "Dentist appointment")
        event = ScheduleEvent.objects.get(title="Dentist appointment")
        self.assertEqual(self.client.get(reverse("event_edit", args=[event.pk])).status_code, 404)


class SharedWorksScheduleTests(TestCase):
    """Works and Schedule events gain a shared option (mirroring shared todos)."""

    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")
        from django.core.management import call_command

        self.call_command = call_command

    def login(self, username="kave1"):
        self.client.force_login(User.objects.get(username=username))

    def _create_work(self, shared=False, **overrides):
        defaults = {
            "title": "Joint launch plan",
            "description": "",
            "start_date": timezone.localdate().isoformat(),
            "due_date": (timezone.localdate() + timedelta(days=2)).isoformat(),
            "due_time": "17:00",
            "priority": "high",
            "status": "in_progress",
            "progress_percentage": "10",
            "reminder_offsets": ["1h"],
        }
        if shared:
            defaults["is_shared"] = "on"
        defaults.update(overrides)
        return self.client.post(reverse("work_create"), defaults)

    def _create_event(self, shared=False, **overrides):
        defaults = {
            "title": "Joint planning session",
            "event_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            "start_time": "10:00",
            "end_time": "11:00",
            "reminder_minutes_before": "",
            "repeat_type": "none",
            "repeat_interval": "1",
        }
        if shared:
            defaults["is_shared"] = "on"
        defaults.update(overrides)
        return self.client.post(reverse("event_create"), defaults)

    def test_shared_work_lives_in_partner_tabs_and_private_stays_hidden(self):
        self.login()
        self._create_work(shared=True, title="Joint launch plan")
        self._create_work(title="Secret side project")
        shared_work = Work.objects.get(title="Joint launch plan")
        private_work = Work.objects.get(title="Secret side project")

        self.login("kave2")
        shared_page = self.client.get(reverse("work_list") + "?tab=shared")
        self.assertIn(
            "Joint launch plan", [w.title for w in shared_page.context["works"]]
        )
        my_page = self.client.get(reverse("work_list") + "?tab=my")
        my_titles = [w.title for w in my_page.context["works"]]
        self.assertNotIn("Joint launch plan", my_titles)
        self.assertNotIn("Secret side project", my_titles)
        self.assertNotContains(my_page, "Secret side project")

        # The partner may open and update a shared work…
        self.assertEqual(
            self.client.get(reverse("work_edit", args=[shared_work.pk])).status_code, 200
        )
        response = self.client.post(
            reverse("work_status", args=[shared_work.pk]),
            {"status": "completed"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        shared_work.refresh_from_db()
        self.assertEqual(shared_work.status, "completed")

        # …but a private work of the other member stays 404.
        self.assertEqual(
            self.client.get(reverse("work_edit", args=[private_work.pk])).status_code, 404
        )
        self.assertEqual(
            self.client.post(
                reverse("work_delete", args=[private_work.pk]),
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            ).status_code,
            404,
        )

    def test_shared_event_appears_on_partner_schedule(self):
        self.login()
        self._create_event(shared=True, title="Joint planning session")
        self._create_event(title="Dentist visit")
        shared_event = ScheduleEvent.objects.get(title="Joint planning session")
        private_event = ScheduleEvent.objects.get(title="Dentist visit")

        self.login("kave2")
        page = self.client.get(reverse("schedule"))
        self.assertContains(page, "Joint planning session")
        self.assertNotContains(page, "Dentist visit")
        self.assertEqual(
            self.client.get(reverse("event_edit", args=[shared_event.pk])).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse("event_edit", args=[private_event.pk])).status_code, 404
        )

    def test_shared_work_reminder_notifies_both_members(self):
        self.login()
        self._create_work(shared=True, title="Joint launch plan")
        work = Work.objects.get(title="Joint launch plan")
        reminder = work.reminders.first()
        self.assertIsNotNone(reminder)
        WorkReminder.objects.filter(pk=reminder.pk).update(
            reminder_at=timezone.now() - timedelta(minutes=1)
        )
        self.call_command("send_reminders")
        recipients = set(
            Notification.objects.filter(reminder_ref=f"wr:{reminder.pk}").values_list(
                "user", flat=True
            )
        )
        self.assertEqual(recipients, {self.user1.pk, self.user2.pk})

        # Private works still notify only their owner.
        self.login()
        self._create_work(title="Secret side project")
        private = Work.objects.get(title="Secret side project")
        private_reminder = private.reminders.first()
        WorkReminder.objects.filter(pk=private_reminder.pk).update(
            reminder_at=timezone.now() - timedelta(minutes=1)
        )
        self.call_command("send_reminders")
        recipients = set(
            Notification.objects.filter(
                reminder_ref=f"wr:{private_reminder.pk}"
            ).values_list("user", flat=True)
        )
        self.assertEqual(recipients, {self.user1.pk})


class ModuleReminderTests(TestCase):
    """Work/Schedule reminder delivery, snoozing, cancellation and dedupe."""

    def setUp(self):
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026", is_staff=True)
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")
        from django.core.management import call_command

        self.call_command = call_command
        self.work = Work.objects.create(
            user=self.user1,
            title="Submit thesis draft",
            start_date=timezone.localdate(),
            due_date=timezone.localdate() + timedelta(days=1),
            due_time=(timezone.localtime() + timedelta(hours=2)).time(),
            priority="critical",
            status="in_progress",
            reminder_offsets="1h,30m,due",
        )
        self.work.sync_reminders()

    def test_due_work_reminder_creates_notification_once(self):
        reminder = self.work.reminders.filter(reminder_type="1h").first()
        self.assertIsNotNone(reminder)
        # Pretend the reminder time has arrived.
        WorkReminder.objects.filter(pk=reminder.pk).update(reminder_at=timezone.now() - timedelta(minutes=1))

        self.call_command("send_reminders")
        notification = Notification.objects.filter(reminder_ref=f"wr:{reminder.pk}").first()
        self.assertIsNotNone(notification)
        self.assertEqual(notification.user, self.user1)
        self.assertEqual(notification.notification_type, "work")
        self.assertEqual(notification.kind, "reminder")
        self.assertEqual(notification.delivery_status, "in_app")  # no VAPID keys locally
        reminder.refresh_from_db()
        self.assertTrue(reminder.is_sent)

        # Running again must not duplicate (dedupe + is_sent).
        self.call_command("send_reminders")
        self.assertEqual(Notification.objects.filter(reminder_ref=f"wr:{reminder.pk}").count(), 1)

    def test_completed_work_cancels_pending_reminders(self):
        self.work.status = "completed"
        self.work.save()
        self.work.cancel_reminders()
        WorkReminder.objects.filter(work=self.work).update(reminder_at=timezone.now() - timedelta(minutes=1))
        self.call_command("send_reminders")
        self.assertFalse(
            Notification.objects.filter(
                reminder_ref__in=[f"wr:{r.pk}" for r in self.work.reminders.all()]
            ).exists()
        )

    def test_snooze_creates_fresh_notification_later(self):
        reminder = self.work.reminders.filter(reminder_type="1h").first()
        WorkReminder.objects.filter(pk=reminder.pk).update(reminder_at=timezone.now() - timedelta(minutes=1))
        self.call_command("send_reminders")
        notification = Notification.objects.filter(reminder_ref=f"wr:{reminder.pk}").first()
        self.assertIsNotNone(notification)

        # Owner snoozes it by 10 minutes.
        self.client.force_login(self.user1)
        response = self.client.post(
            reverse("notification_snooze", args=[notification.pk]),
            {"minutes": 10},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        reminder.refresh_from_db()
        self.assertFalse(reminder.is_sent)
        self.assertTrue(reminder.is_active)
        self.assertEqual(reminder.snooze_count, 1)
        notification.refresh_from_db()
        self.assertTrue(notification.is_dismissed)

        # When the snoozed time arrives, a *fresh* notification is created.
        WorkReminder.objects.filter(pk=reminder.pk).update(reminder_at=timezone.now() - timedelta(minutes=1))
        self.call_command("send_reminders")
        self.assertEqual(Notification.objects.filter(reminder_ref=f"wr:{reminder.pk}", is_dismissed=False).count(), 1)

    def test_snooze_is_owner_only(self):
        reminder = self.work.reminders.filter(reminder_type="1h").first()
        WorkReminder.objects.filter(pk=reminder.pk).update(reminder_at=timezone.now() - timedelta(minutes=1))
        self.call_command("send_reminders")
        notification = Notification.objects.filter(reminder_ref=f"wr:{reminder.pk}").first()
        self.client.force_login(self.user2)
        response = self.client.post(
            reverse("notification_snooze", args=[notification.pk]),
            {"minutes": 10},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 404)

    def test_event_reminder_and_overdue_work_notifications(self):
        event = ScheduleEvent.objects.create(
            user=self.user1,
            title="Conference call",
            event_date=timezone.localdate(),
            start_time=(timezone.localtime() + timedelta(hours=3)).time(),
        )
        ScheduleReminder.objects.create(
            event=event,
            occurrence_date=timezone.localdate(),
            reminder_at=timezone.now() - timedelta(minutes=2),
            dedupe_key=f"sr:{event.pk}:{timezone.localdate().isoformat()}",
        )
        overdue_work = Work.objects.create(
            user=self.user1,
            title="Old draft",
            start_date=timezone.localdate() - timedelta(days=5),
            due_date=timezone.localdate() - timedelta(days=1),
            priority="high",
            status="in_progress",
            reminder_offsets="",
        )
        self.call_command("send_reminders")

        event_reminder = ScheduleReminder.objects.filter(event=event).first()
        event_notification = Notification.objects.filter(
            reminder_ref=f"sr:{event_reminder.pk}"
        ).first()
        self.assertIsNotNone(event_notification)
        self.assertEqual(event_notification.notification_type, "schedule")

        overdue = Notification.objects.filter(
            dedupe_key=f"work-overdue:{overdue_work.pk}"
        ).first()
        self.assertIsNotNone(overdue)
        self.assertEqual(overdue.kind, "overdue")
        self.assertEqual(overdue.notification_type, "work")

        # Idempotent on the next run.
        self.call_command("send_reminders")
        self.assertEqual(
            Notification.objects.filter(dedupe_key=f"work-overdue:{overdue_work.pk}").count(), 1
        )

    @override_settings(VAPID_PUBLIC_KEY="", VAPID_PRIVATE_KEY="")
    def test_push_subscribe_requires_vapid_keys(self):
        self.client.force_login(self.user1)
        payload = {
            "endpoint": "https://push.example.com/abc",
            "keys": {"p256dh": "pub", "auth": "aut"},
        }
        response = self.client.post(
            reverse("push_subscribe"),
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        # VAPID keys are not configured in the test environment.
        self.assertEqual(response.status_code, 501)
        self.assertFalse(PushSubscription.objects.exists())

    def test_notification_poll_returns_new_rows(self):
        Notification.objects.create(
            user=self.user1,
            kind="reminder",
            notification_type="work",
            title="Work reminder",
            message="Due soon",
            dedupe_key="poll-test-1",
        )
        self.client.force_login(self.user1)
        response = self.client.get(reverse("notification_poll"), {"since": "0"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["notifications"]), 1)
        self.assertEqual(data["notifications"][0]["type"], "work")

    def test_poll_runs_reminder_scheduler(self):
        """An open tab's poll must raise due reminders without any cron task."""
        from django.core.cache import cache

        cache.clear()
        Todo.objects.create(
            user=self.user1,
            title="Poll-triggered todo",
            due_date=timezone.localdate(),
            priority="high",
        )
        self.client.force_login(self.user1)
        response = self.client.get(reverse("notification_poll"), {"since": "0"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            Notification.objects.filter(
                user=self.user1, title__icontains="Todo due"
            ).exists(),
            "poll endpoint should have run send_reminders",
        )
        cache.clear()

    def test_poll_scheduler_is_throttled(self):
        """The reminder command runs at most once per throttle window."""
        from unittest.mock import patch

        from django.core.cache import cache

        from core.settings_views import POLL_SCHEDULER_INTERVAL, _run_reminders_if_due

        cache.clear()
        with patch("core.settings_views.call_command") as mock_cmd:
            _run_reminders_if_due()
            _run_reminders_if_due()
            _run_reminders_if_due()
        self.assertEqual(mock_cmd.call_count, 1)

        # Expire the throttle window and confirm it fires again.
        cache.delete("kave:reminder-scheduler:last-run")
        with patch("core.settings_views.call_command") as mock_cmd:
            _run_reminders_if_due()
        self.assertEqual(mock_cmd.call_count, 1)
        self.assertGreater(POLL_SCHEDULER_INTERVAL, 0)
        cache.clear()

    def test_poll_scheduler_failure_does_not_break_poll(self):
        """A scheduler crash must degrade to a normal (empty) poll response."""
        from unittest.mock import patch

        from django.core.cache import cache

        cache.clear()
        self.client.force_login(self.user1)
        with patch(
            "core.settings_views.call_command", side_effect=RuntimeError("boom")
        ):
            response = self.client.get(reverse("notification_poll"), {"since": "0"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["notifications"], [])
        cache.clear()


class TodoReminderTests(TestCase):
    """Todo due/overdue notifications and their presence on the inbox page."""

    def setUp(self):
        from django.core.management import call_command

        self.call_command = call_command
        self.user1 = User.objects.create_user("kave1", "kave1@example.com", "KaveThings#2026")
        self.user2 = User.objects.create_user("kave2", "kave2@example.com", "KaveThings#2027")

    def test_due_today_todo_notifies_owner_once(self):
        todo = Todo.objects.create(
            user=self.user1, title="Buy milk", due_date=timezone.localdate(), priority="high"
        )
        self.call_command("send_reminders")

        notification = Notification.objects.filter(
            dedupe_key=f"todo-due:{todo.pk}:{self.user1.pk}"
        ).first()
        self.assertIsNotNone(notification)
        self.assertEqual(notification.notification_type, "todo")
        self.assertEqual(notification.kind, "reminder")
        self.assertEqual(notification.user, self.user1)
        self.assertIn("due today", notification.message)

        # Idempotent on the next run.
        self.call_command("send_reminders")
        self.assertEqual(Notification.objects.filter(dedupe_key__startswith=f"todo-due:{todo.pk}:").count(), 1)

    def test_overdue_todo_notifies_and_shared_todo_notifies_both(self):
        overdue = Todo.objects.create(
            user=self.user1, title="Old chore", due_date=timezone.localdate() - timedelta(days=1)
        )
        shared = Todo.objects.create(
            user=self.user1, title="Pack bags", todo_type="shared", due_date=timezone.localdate()
        )
        self.call_command("send_reminders")

        overdue_note = Notification.objects.filter(
            dedupe_key=f"todo-overdue:{overdue.pk}:{self.user1.pk}"
        ).first()
        self.assertIsNotNone(overdue_note)
        self.assertEqual(overdue_note.kind, "overdue")

        # Shared todos are visible to both members, so both get notified.
        self.assertEqual(
            Notification.objects.filter(dedupe_key__startswith=f"todo-due:{shared.pk}:").count(), 2
        )
        self.assertTrue(
            Notification.objects.filter(
                dedupe_key=f"todo-due:{shared.pk}:{self.user2.pk}", user=self.user2
            ).exists()
        )

    def test_completed_todo_is_not_notified_and_toggle_clears_notices(self):
        done = Todo.objects.create(user=self.user1, title="Done item", due_date=timezone.localdate())
        done.mark_completed(self.user1)
        pending = Todo.objects.create(user=self.user1, title="Pending item", due_date=timezone.localdate())
        self.call_command("send_reminders")

        self.assertFalse(Notification.objects.filter(dedupe_key__startswith=f"todo-due:{done.pk}:").exists())
        self.assertTrue(Notification.objects.filter(dedupe_key__startswith=f"todo-due:{pending.pk}:").exists())

        # Completing the pending todo marks its open notices read.
        self.client.force_login(self.user1)
        self.client.post(reverse("todo_toggle", args=[pending.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        pending.refresh_from_db()
        self.assertTrue(pending.is_completed)
        self.assertTrue(
            Notification.objects.filter(
                notification_type="todo", related_object_id=pending.pk, is_read=True
            ).exists()
        )

    def test_notification_page_renders_todo_and_schedule_notices(self):
        Notification.objects.create(
            user=self.user1,
            kind="reminder",
            notification_type="todo",
            title="Todo due today",
            message="“Buy milk” is due today.",
            dedupe_key="inbox-todo-1",
        )
        Notification.objects.create(
            user=self.user1,
            kind="reminder",
            notification_type="schedule",
            title="Event reminder",
            message="“Anniversary dinner” on Sun, 14 Dec.",
            dedupe_key="inbox-schedule-1",
        )
        self.client.force_login(self.user1)
        response = self.client.get(reverse("notifications"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Todo due today", content)
        self.assertIn("Event reminder", content)
        self.assertIn("Todo", content)
        self.assertIn("Schedule", content)


class PushDeliveryTests(TestCase):
    """VAPID claim formatting, delivery status surfacing and check_push."""

    def setUp(self):
        from django.core.management import call_command

        self.call_command = call_command
        self.user = User.objects.create_user("pushuser", "push@example.com", "KaveThings#2026")
        PushSubscription.objects.create(
            user=self.user,
            endpoint="https://fcm.googleapis.com/fcm/send/abc",
            p256dh="p256dh-key",
            auth="auth-key",
        )

    def test_vapid_claim_is_prefixed_with_mailto(self):
        from unittest.mock import patch

        from core.push import send_push

        with self.settings(
            VAPID_PUBLIC_KEY="pub", VAPID_PRIVATE_KEY="priv", VAPID_CLAIM_EMAIL="admin@kave.local"
        ):
            with patch("pywebpush.webpush") as mock_webpush:
                status = send_push(self.user, "Title", "Body")

        self.assertEqual(status, "sent")
        claims = mock_webpush.call_args.kwargs["vapid_claims"]
        self.assertEqual(claims["sub"], "mailto:admin@kave.local")

    def test_check_push_reports_configuration_and_devices(self):
        from io import StringIO

        buf = StringIO()
        self.call_command("check_push", stdout=buf)
        output = buf.getvalue()
        self.assertIn("VAPID keys", output)
        self.assertIn("pushuser", output)
        self.assertIn("fcm.googleapis.com", output)
        self.assertIn("Bottom line", output)

    def test_settings_page_shows_last_delivery_status(self):
        Notification.objects.create(
            user=self.user,
            kind="reminder",
            notification_type="work",
            title="Work reminder",
            message="Due soon",
            delivery_status="failed",
            sent_at=timezone.now(),
            dedupe_key="delivery-1",
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("settings"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Last reminder delivery", content)
        self.assertIn("push failed", content)


class DocumentVaultTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.owner = User.objects.create_user(
            "vaultowner", "owner@example.com", "KaveThings#2026"
        )
        self.recipient = User.objects.create_user(
            "vaultrecipient", "recipient@example.com", "KaveThings#2027"
        )
        self.category = DocumentCategory.objects.filter(owner__isnull=True).first()

    def _upload_pdf(self, title="Resume", **overrides):
        data = {
            "files": [SimpleUploadedFile("resume.pdf", b"%PDF-1.4\n%vault", content_type="application/pdf")],
            "titles": [title],
            "category": str(self.category.pk),
            "description": "Current resume",
            "expiry_date": "",
            "expiry_reminder_days": "30",
            "expiry_reminder_enabled": "on",
        }
        data.update(overrides)
        return self.client.post(
            reverse("document_upload"),
            data,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

    def test_multi_document_upload_records_metadata_and_secure_file(self):
        self.client.force_login(self.owner)
        response = self._upload_pdf()
        self.assertEqual(response.status_code, 201)
        document = Document.objects.get(title="Resume")
        self.assertEqual(document.owner, self.owner)
        self.assertEqual(document.file_type, "pdf")
        self.assertEqual(document.file_size, len(b"%PDF-1.4\n%vault"))
        self.assertEqual(document.original_filename, "resume.pdf")
        self.assertEqual(
            self.client.get(document.file.url).status_code,
            404,
            "The raw media URL must not expose private uploads.",
        )

        preview = self.client.get(reverse("document_preview", args=[document.pk]))
        self.assertEqual(preview.status_code, 200)
        preview.close()
        download = self.client.get(reverse("document_download", args=[document.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download["Content-Disposition"])
        download.close()

    def test_document_is_private_until_shared_and_revocation_is_immediate(self):
        self.client.force_login(self.owner)
        self._upload_pdf()
        document = Document.objects.get()

        self.client.force_login(self.recipient)
        self.assertEqual(
            self.client.get(reverse("document_detail", args=[document.pk])).status_code,
            404,
        )

    def test_document_replacement_updates_metadata_and_removes_old_file(self):
        self.client.force_login(self.owner)
        self._upload_pdf()
        document = Document.objects.get()
        old_file_name = document.file.name
        response = self.client.post(
            reverse("document_edit", args=[document.pk]),
            {
                "title": "Updated Resume",
                "category": str(self.category.pk),
                "description": "Revised",
                "file": SimpleUploadedFile(
                    "resume-v2.pdf",
                    b"%PDF-1.7\n%updated",
                    content_type="application/pdf",
                ),
                "expiry_date": "",
                "expiry_reminder_enabled": "on",
                "expiry_reminder_days": "30",
            },
        )
        self.assertEqual(response.status_code, 302)
        document.refresh_from_db()
        self.assertEqual(document.title, "Updated Resume")
        self.assertEqual(document.original_filename, "resume-v2.pdf")
        self.assertEqual(document.file_type, "pdf")
        self.assertFalse(document.file.storage.exists(old_file_name))
        download = self.client.get(reverse("document_download", args=[document.pk]))
        self.assertEqual(download.status_code, 200)
        download.close()

        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("document_share", args=[document.pk]),
            {"recipient": str(self.recipient.pk), "permission_level": "view_only"},
        )
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.recipient)
        self.assertEqual(
            self.client.get(reverse("document_detail", args=[document.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("document_download", args=[document.pk])).status_code,
            404,
        )

        access = SharedAccess.objects.get()
        self.client.force_login(self.owner)
        self.client.post(
            reverse("document_share", args=[document.pk]),
            {"recipient": str(self.recipient.pk), "permission_level": "shared"},
        )
        self.client.force_login(self.recipient)
        self.assertEqual(
            self.client.get(reverse("document_download", args=[document.pk])).status_code,
            200,
        )

        self.client.force_login(self.owner)
        self.client.post(reverse("shared_access_revoke", args=[access.pk]))
        self.client.force_login(self.recipient)
        self.assertEqual(
            self.client.get(reverse("document_detail", args=[document.pk])).status_code,
            404,
        )

    def test_expiry_reminder_is_created_once(self):
        self.client.force_login(self.owner)
        response = self._upload_pdf(
            expiry_date=(timezone.localdate() + timedelta(days=1)).isoformat(),
            expiry_reminder_days="1",
        )
        self.assertEqual(response.status_code, 201)
        document = Document.objects.get()
        self.assertEqual(document.expiry_status, "upcoming")

        from django.core.management import call_command

        call_command("send_reminders")
        notification = Notification.objects.get(
            dedupe_key=f"document-expiry:{document.pk}:{document.expiry_date.isoformat()}"
        )
        self.assertEqual(notification.user, self.owner)
        call_command("send_reminders")
        self.assertEqual(
            Notification.objects.filter(
                dedupe_key=f"document-expiry:{document.pk}:{document.expiry_date.isoformat()}"
            ).count(),
            1,
        )


class DocumentPickerTests(TestCase):
    """The in-app viewer's document picker endpoint."""

    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.owner = User.objects.create_user(
            "pickerowner", "pickerowner@example.com", "KaveThings#2026"
        )
        self.recipient = User.objects.create_user(
            "pickerrecipient", "pickerrecipient@example.com", "KaveThings#2027"
        )
        self.stranger = User.objects.create_user(
            "pickerstranger", "pickerstranger@example.com", "KaveThings#2028"
        )
        self.category = DocumentCategory.objects.filter(owner__isnull=True).first()

    def _upload_pdf(self, owner, title):
        self.client.force_login(owner)
        response = self.client.post(
            reverse("document_upload"),
            {
                "files": [SimpleUploadedFile("doc.pdf", b"%PDF-1.4\n%picker", content_type="application/pdf")],
                "titles": [title],
                "category": str(self.category.pk),
                "description": "",
                "expiry_date": "",
                "expiry_reminder_days": "30",
                "expiry_reminder_enabled": "on",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 201)
        return Document.objects.get(title=title)

    def _picker_titles(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse("document_picker"))
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        return [item["title"] for item in payload["documents"]], payload["documents"]

    def test_picker_returns_own_and_shared_documents_only(self):
        own = self._upload_pdf(self.owner, "Owner Resume")
        shared = self._upload_pdf(self.owner, "Shared Contract")
        self.client.force_login(self.owner)
        self.client.post(
            reverse("document_share", args=[shared.pk]),
            {"recipient": str(self.recipient.pk), "permission_level": "view_only"},
        )
        stranger_doc = self._upload_pdf(self.stranger, "Stranger Notes")

        titles, items = self._picker_titles(self.recipient)
        self.assertEqual(titles, ["Shared Contract"])
        self.assertEqual(items[0]["id"], shared.pk)
        self.assertFalse(items[0]["is_owner"])
        self.assertTrue(items[0]["preview_url"].endswith(f"/documents/{shared.pk}/preview/"))

        titles, items = self._picker_titles(self.owner)
        self.assertCountEqual(titles, ["Owner Resume", "Shared Contract"])
        self.assertTrue(all(item["is_owner"] for item in items))

        titles, _ = self._picker_titles(self.stranger)
        self.assertEqual(titles, ["Stranger Notes"])
        self.assertNotIn("Owner Resume", titles)
        self.assertNotIn("Shared Contract", titles)

    def test_picker_requires_login_and_ignores_revoked_shares(self):
        response = self.client.get(reverse("document_picker"))
        self.assertEqual(response.status_code, 302)

        document = self._upload_pdf(self.owner, "Revoked Doc")
        self.client.force_login(self.owner)
        self.client.post(
            reverse("document_share", args=[document.pk]),
            {"recipient": str(self.recipient.pk), "permission_level": "view_only"},
        )
        access = SharedAccess.objects.get(object_id=document.pk, recipient=self.recipient)
        access.is_active = False
        access.save(update_fields=["is_active"])

        titles, _ = self._picker_titles(self.recipient)
        self.assertEqual(titles, [])

    def test_detail_page_offers_in_app_viewer_instead_of_iframe(self):
        document = self._upload_pdf(self.owner, "Viewer Resume")
        self.client.force_login(self.owner)
        response = self.client.get(reverse("document_detail", args=[document.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-kave-pdf-url")
        self.assertContains(response, "View in app")
        self.assertNotContains(response, "<iframe")


class GallerySharingTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.owner = User.objects.create_user(
            "galleryowner", "gallery-owner@example.com", "KaveThings#2026"
        )
        self.recipient = User.objects.create_user(
            "galleryrecipient", "gallery-recipient@example.com", "KaveThings#2027"
        )

    def test_multiple_gallery_uploads_are_private_and_shareable(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("image_upload"),
            {
                "images": [
                    SimpleUploadedFile("one.png", make_image_bytes("PNG"), content_type="image/png"),
                    SimpleUploadedFile("two.png", make_image_bytes("PNG"), content_type="image/png"),
                ],
                "captions": ["First", "Second"],
                "description": "Shared memory",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(ActivityImage.objects.count(), 2)
        image = ActivityImage.objects.get(caption="First")
        self.assertTrue(image.thumbnail)

        self.client.force_login(self.recipient)
        self.assertEqual(
            self.client.get(reverse("image_detail", args=[image.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("image_preview", args=[image.pk])).status_code,
            404,
        )

        self.client.force_login(self.owner)
        self.client.post(
            reverse("image_share", args=[image.pk]),
            {"recipient": str(self.recipient.pk), "permission_level": "shared"},
        )
        self.client.force_login(self.recipient)
        self.assertEqual(
            self.client.get(reverse("image_detail", args=[image.pk])).status_code,
            200,
        )
        download = self.client.get(reverse("image_download", args=[image.pk]))
        self.assertEqual(download.status_code, 200)
        download.close()

        access = SharedAccess.objects.get(
            object_id=image.pk,
            content_type=ContentType.objects.get_for_model(ActivityImage),
        )
        self.client.force_login(self.owner)
        self.client.post(reverse("shared_access_revoke", args=[access.pk]))
        self.client.force_login(self.recipient)
        self.assertEqual(
            self.client.get(reverse("image_preview", args=[image.pk])).status_code,
            404,
        )

    def test_dashboard_recent_images_only_show_viewable_images(self):
        """The dashboard strip must not link images the member cannot open."""
        self.client.force_login(self.owner)
        self.client.post(
            reverse("image_upload"),
            {
                "images": [
                    SimpleUploadedFile("one.png", make_image_bytes("PNG"), content_type="image/png"),
                ],
                "captions": ["Owner only"],
                "description": "",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        private_image = ActivityImage.objects.get(caption="Owner only")

        # Recipient sees no unshared image on the dashboard…
        self.client.force_login(self.recipient)
        page = self.client.get(reverse("dashboard"))
        self.assertNotContains(page, reverse("image_thumbnail", args=[private_image.pk]))

        # …but once it is shared, the strip (and the thumbnail) work.
        self.client.force_login(self.owner)
        self.client.post(
            reverse("image_share", args=[private_image.pk]),
            {"recipient": str(self.recipient.pk), "permission_level": "shared"},
        )
        self.client.force_login(self.recipient)
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, reverse("image_thumbnail", args=[private_image.pk]))
        thumb = self.client.get(reverse("image_thumbnail", args=[private_image.pk]))
        self.assertEqual(thumb.status_code, 200)
        thumb.close()
