"""Check that the site's jobs and certificate are healthy, and email administrators if not.

Run it every hour from the same scheduler as the nightly sync. It checks the
last schedule sync, the last backup, the HTTPS certificate, pending database
updates, and (once a day) the audit trail. A problem is emailed when it
appears, again every ALERT_REPEAT_HOURS while it lasts, and once when fixed.
Without EMAIL_HOST it only writes to the log. See docs/site-health.md.
"""

from django.core.management.base import BaseCommand

from syllabrary import alerts, mail


class Command(BaseCommand):
    help = "Check sync, backups, certificate, database and audit trail; email administrators about problems."

    def add_arguments(self, parser):
        parser.add_argument("--no-email", action="store_true", help="Only print what is wrong; send nothing.")
        parser.add_argument(
            "--verify-audit", action="store_true", help="Verify the audit trail now, even if it was checked today."
        )

    def handle(self, *args, **options):
        outcome = alerts.run(send=not options["no_email"], force_audit=options["verify_audit"])
        if not outcome.problems:
            self.stdout.write("OK: no problems found.")
        for c in outcome.problems:
            self.stdout.write(f"PROBLEM: {c.title}: {c.summary}")
        for a in outcome.fixed:
            self.stdout.write(f"FIXED: {a.title}")
        if outcome.sent:
            self.stdout.write(f"Emailed {outcome.recipients} address(es).")
        elif outcome.to_send and not options["no_email"]:
            reason = "email isn't set up (EMAIL_HOST)" if not mail.configured() else "see the log for why"
            self.stdout.write(f"Nothing was emailed: {reason}.")
