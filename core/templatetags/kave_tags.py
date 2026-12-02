from django import template
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.simple_tag(takes_context=True)
def query_transform(context, **kwargs):
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        if value is None or value == "":
            query.pop(key, None)
        else:
            query[key] = value
    return query.urlencode()


@register.filter
def priority_class(priority):
    return {"high": "danger", "medium": "warning", "low": "success"}.get(priority, "secondary")


@register.filter
def category_icon(category):
    return {
        "personal": "bi-person-heart",
        "work": "bi-briefcase",
        "study": "bi-book",
        "health": "bi-heart-pulse",
        "home": "bi-house-heart",
        "routine": "bi-sunrise",
        "other": "bi-grid",
    }.get(category, "bi-grid")


@register.filter
def initials(user):
    try:
        return user.profile.initials
    except Exception:
        return "K"


@register.filter
def display_name(user):
    try:
        return user.profile.name
    except Exception:
        return getattr(user, "username", "KAVE")


@register.filter
def pct(value, total):
    try:
        total = int(total)
        if total <= 0:
            return 0
        return round((float(value) / total) * 100)
    except (TypeError, ValueError):
        return 0


@register.filter
def is_owner(item, user):
    return getattr(item, "user_id", None) == getattr(user, "id", None)


@register.filter
def feed_tone(action):
    if "completed" in action or "created" in action:
        return "positive"
    if "deleted" in action:
        return "negative"
    return "neutral"


@register.filter
def event_count(events):
    try:
        return len(events or [])
    except Exception:
        return 0


@register.filter
def timesince_short(value):
    from django.utils.timesince import timesince
    try:
        return timesince(value).split(",")[0] + " ago"
    except Exception:
        return ""


@register.simple_tag
def tone_badge(action):
    tone = feed_tone(action)
    return mark_safe(
        {
            "positive": "kave-badge kave-badge-success",
            "negative": "kave-badge kave-badge-danger",
            "neutral": "kave-badge kave-badge-muted",
        }.get(tone, "kave-badge")
    )
