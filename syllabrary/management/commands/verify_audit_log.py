"""Check that no audit event was changed or removed directly in the database.

Each event stores a hash of its own content and of the event before it. This
recomputes them in order. Any edit to a stored event, or a removed event in the
middle, breaks the chain and is reported. (Old events removed by
prune_audit_log are expected: the chain then starts at the oldest kept event.)
The hourly ``check_health`` runs the same check once a day and emails
administrators if it fails.
"""

from django.core.management.base import BaseCommand, CommandError

from syllabrary.audit import verify_chain
from syllabrary.models import Heartbeat


class Command(BaseCommand):
    help = "Verify the audit trail's hash chain. Exits with an error if anything was altered."

    def handle(self, *args, **options):
        count, problems = verify_chain()
        Heartbeat.beat(
            Heartbeat.AUDIT_VERIFIED,
            ok=not problems,
            detail=f"{count} events, chain intact" if not problems else f"{len(problems)} problem(s): {problems[0]}",
        )
        if problems:
            for p in problems[:50]:
                self.stderr.write("PROBLEM: " + p)
            raise CommandError(f"The audit trail fails verification ({len(problems)} problem(s)).")
        self.stdout.write(f"OK: {count} audit events, chain intact.")
