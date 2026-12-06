"""One-shot Web Push health check for the deployed server.

Run it in the PythonAnywhere console:

    python manage.py check_push

It reports server configuration, registered devices and the most recent
delivery outcomes so a broken push pipeline is obvious without digging
through logs.
"""
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from core.models import Notification, PushSubscription


class Command(BaseCommand):
    help = "Report Web Push configuration, registered devices and delivery history."

    def handle(self, *args, **options):
        write = self.stdout.write
        bad = self.style.ERROR
        good = self.style.SUCCESS

        write("\n=== KAVE Things Web Push check ===\n")

        # 1. Server-side configuration -------------------------------------
        write("--- Server configuration ---")
        public = getattr(settings, "VAPID_PUBLIC_KEY", "")
        private = getattr(settings, "VAPID_PRIVATE_KEY", "")
        keys_ok = bool(public and private)
        if keys_ok:
            write(good(f"VAPID keys: configured (public key {len(public)} chars)"))
        else:
            write(bad("VAPID keys: MISSING — push cannot be sent."))
            write(bad("  Fix: python manage.py generate_vapid_keys --write  (then restart the app)"))

        try:
            import pywebpush  # noqa: F401

            write(good("pywebpush: installed"))
            pywebpush_ok = True
        except ImportError:
            write(bad("pywebpush: NOT INSTALLED — push cannot be sent."))
            write(bad("  Fix: pip install -r requirements.txt"))
            pywebpush_ok = False

        claim = getattr(settings, "VAPID_CLAIM_EMAIL", "admin@kave.local")
        if claim.startswith(("mailto:", "http://", "https://")):
            write(good(f"VAPID contact claim: {claim}"))
        else:
            write(f"VAPID contact claim: {claim} (will be sent as mailto:{claim})")

        # 2. Registered devices ---------------------------------------------
        write("\n--- Registered devices ---")
        any_subs = False
        for user in User.objects.filter(is_active=True).order_by("username"):
            subs = PushSubscription.objects.filter(user=user)
            count = subs.count()
            any_subs = any_subs or count > 0
            write((good if count else bad)(f"{user.username}: {count} device(s)"))
            for sub in subs:
                host = urlparse(sub.endpoint).netloc or "unknown endpoint"
                write(f"    - {host} (registered {sub.created_at:%d %b %Y %H:%M})")
        if not any_subs:
            write(bad("No devices registered - open Settings on the phone and tap"))
            write(bad('"Enable notifications" first.'))

        # 3. Recent delivery outcomes ---------------------------------------
        write("\n--- Reminder delivery history ---")
        counts = {}
        for row in Notification.objects.values("delivery_status").order_by():
            status = row["delivery_status"]
            counts[status] = counts.get(status, 0) + 1
        if counts:
            for status, num in sorted(counts.items()):
                write(f"    {status}: {num}")
        else:
            write("    no notifications yet")

        failed = Notification.objects.filter(delivery_status="failed").order_by("-pk").first()
        if failed:
            write(bad(f"  Last failure: '{failed.title}' at {failed.created_at:%d %b %Y %H:%M}"))
            write(bad("  Check the PythonAnywhere error log for 'Push delivery failed'."))

        last = Notification.objects.order_by("-pk").first()
        if last:
            write(f"\nNewest notification: {last.created_at:%d %b %Y %H:%M} "
                  f"(delivery: {last.delivery_status})")

        # 4. Bottom line -----------------------------------------------------
        write("\n--- Bottom line ---")
        if keys_ok and pywebpush_ok and any_subs and not failed:
            write(good("Server side looks healthy. If the phone still shows nothing:"))
            write("  1. On the phone, open Settings and confirm 'Permission granted'.")
            write("  2. iPhone: install the site to the Home Screen first (Share ->")
            write("     Add to Home Screen) — Safari only delivers push to installed PWAs.")
            write("  3. Android: keep the site open once after enabling, then background it.")
            write("  4. Wait for the next reminder; the scheduler runs every few minutes.")
        elif not keys_ok:
            write(bad("Configure VAPID keys first (see above), then re-run this check."))
        elif not pywebpush_ok:
            write(bad("Install requirements first (see above), then re-run this check."))
        elif not any_subs:
            write(bad("Register the phone first: Settings -> Enable notifications."))
        elif failed:
            write(bad("Delivery is failing — see the error log note above."))
        write("")
