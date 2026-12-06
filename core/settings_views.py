"""Settings page plus Web Push subscription and notification API endpoints."""
import io
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.management import call_command
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

from .models import (
    Notification,
    PushSubscription,
    ScheduleEvent,
    ScheduleReminder,
    Todo,
    Work,
    WorkReminder,
)


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


def _body(request):
    if request.content_type and "application/json" in request.content_type:
        try:
            return json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST.dict()


@login_required
def settings_page(request):
    profile = request.user.profile
    context = {
        "profile": profile,
        "vapid_public_key": getattr(settings, "VAPID_PUBLIC_KEY", ""),
        "push_configured": bool(getattr(settings, "VAPID_PUBLIC_KEY", "")),
        "subscription_count": PushSubscription.objects.filter(user=request.user).count(),
        "last_delivery": (
            Notification.objects.filter(
                user=request.user, delivery_status__in=("sent", "failed")
            )
            .order_by("-pk")
            .first()
        ),
        "unread_count": Notification.objects.filter(
            user=request.user, is_read=False, is_dismissed=False
        ).count(),
        "todo_count": Todo.visible_to(request.user).filter(is_completed=False).count(),
        "work_count": Work.objects.filter(user=request.user).exclude(status="completed").count(),
        "event_count": ScheduleEvent.objects.filter(user=request.user).count(),
        "page_title": "Settings",
        "active_page": "settings",
    }
    return render(request, "settings/settings.html", context)


# ---------------------------------------------------------------------------
# Web Push
# ---------------------------------------------------------------------------
@require_POST
@login_required
def push_subscribe(request):
    data = _body(request)
    endpoint = (data.get("endpoint") or "").strip()
    keys = data.get("keys") or {}
    p256dh = (keys.get("p256dh") or "").strip()
    auth = (keys.get("auth") or "").strip()
    if not endpoint or not p256dh or not auth:
        return JsonResponse({"ok": False, "error": "Invalid subscription payload."}, status=400)
    if not getattr(settings, "VAPID_PUBLIC_KEY", ""):
        return JsonResponse(
            {"ok": False, "error": "Push is not configured on this server yet."},
            status=501,
        )
    PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={"user": request.user, "p256dh": p256dh, "auth": auth},
    )
    return JsonResponse({"ok": True, "subscriptions": PushSubscription.objects.filter(user=request.user).count()})


@require_POST
@login_required
def push_unsubscribe(request):
    data = _body(request)
    endpoint = (data.get("endpoint") or "").strip()
    deleted = 0
    if endpoint:
        deleted, _ = PushSubscription.objects.filter(user=request.user, endpoint=endpoint).delete()
    else:
        deleted, _ = PushSubscription.objects.filter(user=request.user).delete()
    return JsonResponse({"ok": True, "deleted": deleted})


# ---------------------------------------------------------------------------
# Foreground notification polling
# ---------------------------------------------------------------------------
# The deployed site has no external scheduler (PythonAnywhere scheduled task);
# instead, any open tab's poll runs the reminder command itself, throttled to
# once a minute. send_reminders is idempotent (dedupe keys), so even if two
# requests race past the throttle, no duplicate notifications are created.
POLL_SCHEDULER_INTERVAL = 60  # seconds


def _run_reminders_if_due():
    """Run ``send_reminders`` at most once per POLL_SCHEDULER_INTERVAL."""
    lock_key = "kave:reminder-scheduler:last-run"
    # cache.add is atomic: only one caller wins the throttle window.
    if not cache.add(lock_key, timezone.now().timestamp(), POLL_SCHEDULER_INTERVAL):
        return
    try:
        call_command("send_reminders", stdout=io.StringIO(), stderr=io.StringIO())
    except Exception:  # pragma: no cover - defensive: never break the poll
        logger.exception("send_reminders failed inside notification poll")


@login_required
def notification_poll(request):
    """Return notifications created since ``?since`` for foreground display."""
    _run_reminders_if_due()
    since_id = request.GET.get("since", "0")
    try:
        since_id = int(since_id)
    except (TypeError, ValueError):
        since_id = 0
    items = Notification.objects.filter(
        user=request.user, is_dismissed=False, pk__gt=since_id
    ).order_by("pk")[:20]
    payload = [
        {
            "id": item.id,
            "title": item.title,
            "message": item.message,
            "url": item.url or "/notifications/",
            "type": item.notification_type,
        }
        for item in items
    ]
    return JsonResponse({"notifications": payload})


# ---------------------------------------------------------------------------
# Snooze a reminder from the notification list
# ---------------------------------------------------------------------------
@require_POST
@login_required
def notification_snooze(request, pk):
    minutes = 10
    try:
        minutes = max(1, min(1440, int(_body(request).get("minutes", 10))))
    except (TypeError, ValueError):
        minutes = 10

    item = Notification.objects.filter(pk=pk, user=request.user).first()
    if item is None:
        return JsonResponse({"ok": False, "error": "Notification not found."}, status=404)
    if not item.reminder_ref:
        return JsonResponse({"ok": False, "error": "This notification cannot be snoozed."}, status=400)

    kind, _, raw_id = item.reminder_ref.partition(":")
    snoozed_until = timezone.now() + timedelta(minutes=minutes)
    if kind == "wr":
        reminder = WorkReminder.objects.filter(pk=raw_id, work__user=request.user).first()
        if reminder:
            reminder.snooze(minutes)
    elif kind == "sr":
        reminder = ScheduleReminder.objects.filter(pk=raw_id, event__user=request.user).first()
        if reminder:
            reminder.snooze(minutes)
    else:
        return JsonResponse({"ok": False, "error": "Unknown reminder reference."}, status=400)

    # Retire the current notification; a fresh one arrives after the snooze.
    item.is_read = True
    item.is_dismissed = True
    item.save(update_fields=["is_read", "is_dismissed"])
    return JsonResponse(
        {
            "ok": True,
            "snoozed_until": snoozed_until.isoformat(),
            "minutes": minutes,
        }
    )


@login_required
def settings_redirect(request):
    return redirect("settings")
