"""Remove audit events older than the retention period (AUDIT_RETENTION_DAYS).

Meant to run nightly. With AUDIT_RETENTION_DAYS=0 (the default) it keeps
everything and does nothing. The server log keeps its own copy of every
event, under the log retention rules of wherever logs are sent.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from syllabrary import audit
from syllabrary.models import AuditEvent


class Command(BaseCommand):
    help = "Delete audit events older than AUDIT_RETENTION_DAYS (or --days). Records that it ran."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, help="Override AUDIT_RETENTION_DAYS for this run.")

    def handle(self, *args, days=None, **options):
        days = settings.AUDIT_RETENTION_DAYS if days is None else days
        if days < 0:
            raise CommandError("--days must be 0 (keep everything) or more.")
        if days == 0:
            self.stdout.write("AUDIT_RETENTION_DAYS is 0: keeping every audit event.")
            return
        cutoff = timezone.now() - timedelta(days=days)
        old = AuditEvent.objects.filter(time__lt=cutoff)
        last = old.order_by("-id").first()
        count = old.count()
        if not count:
            self.stdout.write(f"No audit events older than {days} days.")
            return
        # A bulk delete; AuditEvent.delete() refuses one-by-one deletion elsewhere.
        old.delete()
        audit.record(
            "audit.pruned",
            events=count,
            older_than=cutoff.date().isoformat(),
            last_removed_hash=last.hash,
        )
        self.stdout.write(f"Removed {count} audit events older than {days} days.")
