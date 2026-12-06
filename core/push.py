"""Web Push delivery helpers.

Push is optional: when VAPID keys are not configured the app falls back to
in-app notification history (and the service worker's own display when the
page is open), so nothing breaks on a fresh install.
"""
import json
import logging

from django.conf import settings

logger = logging.getLogger(__name__)

STATUS_NOT_CONFIGURED = "in_app"
STATUS_SENT = "sent"
STATUS_FAILED = "failed"


def push_configured():
    return bool(
        getattr(settings, "VAPID_PRIVATE_KEY", "")
        and getattr(settings, "VAPID_PUBLIC_KEY", "")
    )


def send_push(user, title, body, url="", nid=None):
    """Deliver a Web Push to every registered device of ``user``.

    Returns ``"sent"``, ``"failed"`` or ``"in_app"`` (push unavailable or no
    devices registered) so the caller can record delivery status.
    """
    from .models import PushSubscription

    if not push_configured():
        return STATUS_NOT_CONFIGURED

    subscriptions = list(PushSubscription.objects.filter(user=user))
    if not subscriptions:
        return STATUS_NOT_CONFIGURED

    try:
        from pywebpush import WebPushException, webpush
    except ImportError:  # pragma: no cover - pywebpush is optional at runtime
        logger.warning("pywebpush is not installed; skipping push delivery.")
        return STATUS_NOT_CONFIGURED

    payload = json.dumps(
        {
            "id": nid,
            "title": title,
            "body": body,
            "url": url or "/notifications/",
            "icon": "/static/icons/icon-192.png",
            "badge": "/static/icons/favicon-32.png",
        }
    )
    delivered = 0
    # RFC 8292 requires the VAPID "sub" claim to be a mailto: or URL — some
    # push services (FCM included) reject anything else with a 401.
    claim = getattr(settings, "VAPID_CLAIM_EMAIL", "admin@kave.local")
    if not claim.startswith(("mailto:", "http://", "https://")):
        claim = f"mailto:{claim}"
    for subscription in subscriptions:
        try:
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                },
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": claim},
            )
            delivered += 1
        except WebPushException as exc:
            status = getattr(exc, "response", None)
            code = getattr(status, "status_code", None)
            # 404/410: the subscription expired – drop it so we stop retrying.
            if code in (404, 410):
                subscription.delete()
                logger.info("Removed expired push subscription for %s.", user.username)
            else:
                logger.warning("Push delivery failed for %s: %s", user.username, exc)
        except Exception:  # pragma: no cover - never let push break the scheduler
            logger.exception("Unexpected push error for %s.", user.username)

    if delivered:
        return STATUS_SENT
    # Subscriptions may all have expired above; treat that as "no devices".
    if not PushSubscription.objects.filter(user=user).exists():
        return STATUS_NOT_CONFIGURED
    return STATUS_FAILED
