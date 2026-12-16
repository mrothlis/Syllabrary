"""End a sign-in pause now: python manage.py unlock_login USERNAME [--ip ADDRESS] [--all]."""

from django.core.management.base import BaseCommand, CommandError

from syllabrary import login_throttle
from syllabrary.models import LoginThrottle


class Command(BaseCommand):
    help = (
        "Clear failed sign-in counts and pauses, so a person can sign in with their password again at once. "
        "Use it when the break-glass administrator account was paused by someone else's guesses."
    )

    def add_arguments(self, parser):
        parser.add_argument("username", nargs="?", help="The username to unlock.")
        parser.add_argument("--ip", help="Also clear the count for this network address.")
        parser.add_argument("--all", action="store_true", help="Clear every count and pause.")

    def handle(self, *args, username=None, ip=None, all=False, **options):
        if all:
            count, _ = LoginThrottle.objects.all().delete()
            self.stdout.write(f"Cleared {count} sign-in counters.")
            return
        if not username and not ip:
            raise CommandError("Name a username (or use --ip ADDRESS, or --all).")
        keys = ([login_throttle.username_key(username), login_throttle.code_key(username)] if username else []) + (
            [login_throttle.ip_key(ip)] if ip else []
        )
        count, _ = LoginThrottle.objects.filter(key__in=keys).delete()
        who = " and ".join(x for x in [username, ip] if x)
        self.stdout.write(f"Sign-in for {who} is open again." if count else f"{who} was not paused.")
