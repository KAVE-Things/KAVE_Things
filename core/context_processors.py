from django.utils import timezone

from .models import Notification


def kave_context(request):
    context = {
        "app_name": "KAVE Things",
        "tagline": "Organize Your Tasks. Track Your Days. Capture Your Moments.",
        "today": timezone.localdate(),
    }
    if request.user.is_authenticated:
        unread = Notification.objects.filter(user=request.user, is_read=False, is_dismissed=False)
        context["unread_notification_count"] = unread.count()
        context["recent_notifications"] = list(
            Notification.objects.filter(user=request.user, is_dismissed=False).select_related("task")[:5]
        )
        profile = getattr(request.user, "profile", None)
        if profile is None:
            from .models import UserProfile
            profile = UserProfile.objects.create(user=request.user)
        context["profile"] = profile
    return context
