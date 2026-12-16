"""Reset someone's two-factor sign-in, for example when they lost their phone.

They sign in with their password and set up their authenticator app again
(when TWO_FACTOR_REQUIRED covers them, they are asked to straight away).
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from syllabrary import audit
from syllabrary.models import TwoFactorDevice


class Command(BaseCommand):
    help = "Reset a person's two-factor sign-in, so they set up their authenticator app again."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        user = get_user_model().objects.filter(username=options["username"]).first()
        if user is None:
            raise CommandError(f"There is no user called {options['username']}.")
        deleted, _ = TwoFactorDevice.objects.filter(user=user).delete()
        if not deleted:
            self.stdout.write(f"{user} hadn't set up two-factor sign-in. Nothing to reset.")
            return
        audit.record("auth.two_factor_reset", user=None, id=user.pk, object=str(user))
        self.stdout.write(f"Reset. {user} sets up two-factor sign-in again at their next sign-in.")
