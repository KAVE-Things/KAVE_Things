from datetime import date, datetime, time, timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from io import BytesIO

from core.models import ActivityFeed, ActivityImage, DailyActivity, Notification, Task, TaskOccurrenceCompletion, UserProfile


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
        "activity_feed",
        "calendar",
        "agenda",
        "schedule_create",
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
