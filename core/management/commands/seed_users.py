import os

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError

from core.models import UserProfile


DEFAULT_USERNAME_1 = os.environ.get("KAVE_USER1_USERNAME", "varshan")
DEFAULT_PASSWORD_1 = os.environ.get("KAVE_USER1_PASSWORD", "varshan45")
DEFAULT_USERNAME_2 = os.environ.get("KAVE_USER2_USERNAME", "keerthanaa")
DEFAULT_PASSWORD_2 = os.environ.get("KAVE_USER2_PASSWORD", "keerthu")


class Command(BaseCommand):
    help = (
        "Create or update the two authorised KAVE Things accounts. "
        "User 1 is the administrator; there is no public signup."
    )

    def add_arguments(self, parser):
        parser.add_argument("--username1", default=DEFAULT_USERNAME_1)
        parser.add_argument("--password1", default=DEFAULT_PASSWORD_1)
        parser.add_argument("--username2", default=DEFAULT_USERNAME_2)
        parser.add_argument("--password2", default=DEFAULT_PASSWORD_2)
        parser.add_argument("--display1", default=os.environ.get("KAVE_USER1_NAME", "Varshan"))
        parser.add_argument("--display2", default=os.environ.get("KAVE_USER2_NAME", "Keerthanaa"))
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Reset passwords for existing accounts as well.",
        )

    def handle(self, *args, **options):
        username1 = options["username1"].strip()
        username2 = options["username2"].strip()
        if not username1 or not username2:
            raise CommandError("Both usernames are required.")
        if username1.casefold() == username2.casefold():
            raise CommandError("The two users must have different usernames.")

        for password in (options["password1"], options["password2"]):
            validate_password(password)

        user1, created1 = self._sync_user(
            username1,
            options["password1"],
            options["display1"],
            options["reset_passwords"],
            is_admin=True,
        )
        user2, created2 = self._sync_user(
            username2,
            options["password2"],
            options["display2"],
            options["reset_passwords"],
            is_admin=True,
        )

        # Keep the two current accounts distinct and active without deleting
        # anything an administrator may have created deliberately.
        for user in (user1, user2):
            if not user.is_active:
                user.is_active = True
                user.is_staff = True
                user.is_superuser = True
                user.save(update_fields=["is_active", "is_staff", "is_superuser"])
        # Both authorised users get full staff / admin access.
        for user in (user1, user2):
            user.is_staff = True
            user.is_superuser = True
            user.save(update_fields=["is_staff", "is_superuser"])

        self.stdout.write(self.style.SUCCESS("KAVE Things accounts are ready."))
        self.stdout.write(f"  User 1 (administrator): {username1}")
        self.stdout.write(f"  User 2 (administrator): {username2}")
        if created1 or created2:
            self.stdout.write(
                "  Passwords were taken from the command options / KAVE_USER*_PASSWORD."
            )
        if not options["reset_passwords"]:
            self.stdout.write(
                "  Existing account passwords were left unchanged. Use --reset-passwords to replace them."
            )
        others = User.objects.exclude(pk__in=[user1.pk, user2.pk]).count()
        if others:
            self.stdout.write(
                self.style.WARNING(
                    f"  Note: {others} other account(s) exist in the database. "
                    "KAVE Things itself has no signup page; manage accounts in /admin/ only."
                )
            )

    def _sync_user(self, username, password, display_name, reset_password, is_admin):
        user, created = User.objects.get_or_create(username=username)
        if created or reset_password:
            user.set_password(password)
        user.is_active = True
        if is_admin:
            user.is_staff = True
            user.is_superuser = True
        user.save()
        profile, _ = UserProfile.objects.get_or_create(user=user)
        if display_name and (created or not profile.display_name):
            profile.display_name = display_name
            profile.save(update_fields=["display_name"])
        return user, created
