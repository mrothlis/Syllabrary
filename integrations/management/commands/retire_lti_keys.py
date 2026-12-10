"""Stop publishing old LTI signing keys: python manage.py retire_lti_keys [--days 30]."""

from django.core.management.base import BaseCommand

from integrations.lms.keys import RETIRE_AFTER_DAYS, retire_keys


class Command(BaseCommand):
    help = (
        "Delete LTI signing keys that were replaced (rotated) more than --days days ago, so they leave "
        "/lti/jwks.json. The active key and recently replaced keys are kept."
    )

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=RETIRE_AFTER_DAYS, help=f"Default {RETIRE_AFTER_DAYS}.")

    def handle(self, *args, days, **options):
        if days < 1:
            self.stderr.write("--days must be 1 or more, so a key just replaced stays published for a while.")
            return
        gone = retire_keys(days)
        for kid in gone:
            self.stdout.write(f"Retired signing key {kid}.")
        if not gone:
            self.stdout.write(f"No signing keys were replaced more than {days} days ago.")
