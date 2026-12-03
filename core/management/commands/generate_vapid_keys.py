"""Generate a VAPID key pair for Web Push.

Usage:
    python manage.py generate_vapid_keys            # print keys
    python manage.py generate_vapid_keys --write    # append to .env as well
"""
import base64
import os
from pathlib import Path

from django.core.management.base import BaseCommand
from django.conf import settings


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class Command(BaseCommand):
    help = "Generate VAPID key pair for Web Push notifications."

    def add_arguments(self, parser):
        parser.add_argument(
            "--write",
            action="store_true",
            help="Append the keys to the project .env file (never overwrite).",
        )

    def handle(self, *args, **options):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        private_key = ec.generate_private_key(ec.SECP256R1())
        private_raw = private_key.private_numbers().private_value.to_bytes(32, "big")
        public_raw = private_key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )

        private_b64 = _b64url(private_raw)
        public_b64 = _b64url(public_raw)

        self.stdout.write(self.style.SUCCESS("VAPID keys generated:\n"))
        self.stdout.write(f"VAPID_PUBLIC_KEY={public_b64}")
        self.stdout.write(f"VAPID_PRIVATE_KEY={private_b64}")
        self.stdout.write(
            "\nSet these as environment variables (or in .env) and restart the "
            "server. Keep the private key secret!"
        )

        if options["write"]:
            env_path = Path(settings.BASE_DIR) / ".env"
            existing = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
            lines = []
            if "VAPID_PUBLIC_KEY=" not in existing:
                lines.append(f"VAPID_PUBLIC_KEY={public_b64}")
            if "VAPID_PRIVATE_KEY=" not in existing:
                lines.append(f"VAPID_PRIVATE_KEY={private_b64}")
            if lines:
                with env_path.open("a", encoding="utf-8") as handle:
                    if existing and not existing.endswith("\n"):
                        handle.write("\n")
                    handle.write("\n# Web Push VAPID keys\n")
                    handle.write("\n".join(lines) + "\n")
                self.stdout.write(self.style.SUCCESS(f"\nAppended keys to {env_path}"))
            else:
                self.stdout.write("\n.env already contains VAPID keys; left untouched.")
