"""Delete instructor records that no longer teach any section and have no login.

Useful after a sync changes how instructors are identified, or after old terms
are removed. Instructors linked to a login are always kept.
"""

from django.core.management.base import BaseCommand

from syllabrary.models import Instructor


class Command(BaseCommand):
    help = "Delete instructors with no sections and no linked login."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count them without deleting.")

    def handle(self, *args, dry_run=False, **options):
        qs = Instructor.objects.filter(sections=None, user=None)
        count = qs.count()
        if not dry_run:
            qs.delete()
        self.stdout.write(f"{'Would delete' if dry_run else 'Deleted'} {count} unused instructor records.")
