"""Send a test email, to check the mail relay settings (EMAIL_HOST and the rest)."""

from django.core.management.base import BaseCommand, CommandError

from syllabrary import mail


class Command(BaseCommand):
    help = "Send a test email to the given addresses (default: whoever gets health alerts)."

    def add_arguments(self, parser):
        parser.add_argument("to", nargs="*", help="Email addresses. Default: ALERT_EMAILS or the superusers.")

    def handle(self, *args, **options):
        to = options["to"] or mail.alert_recipients()
        if not to:
            raise CommandError("Say who to send it to: python manage.py send_test_email you@example.edu")
        if not mail.configured():
            raise CommandError("Email isn't set up. Set EMAIL_HOST (and the other EMAIL_ settings) first.")
        if not mail.send(to, "Test email", mail.test_body()):
            raise CommandError("The mail relay didn't accept the email. The log line above says why.")
        self.stdout.write(f"Sent to {', '.join(to)}. If it doesn't arrive, check spam, then ask IT to check the relay.")
