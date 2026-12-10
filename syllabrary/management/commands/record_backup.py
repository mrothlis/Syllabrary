"""Tell Syllabrary a backup was made, so the Site check page and health alerts know.

The bundled backup commands (syllabrary.sh backup and the Linux service's
nightly backup) run this for you. If another tool backs up the database (a
database team's job, a cloud platform), have it run this afterwards, or set
BACKUP_MAX_AGE_HOURS=0 to stop the check.
"""

from django.core.management.base import BaseCommand

from syllabrary.models import Heartbeat


class Command(BaseCommand):
    help = "Record that a backup just finished (or failed, with --failed)."

    def add_arguments(self, parser):
        parser.add_argument("--note", default="", help="A short note shown on the Site check page, e.g. the file name.")
        parser.add_argument("--failed", action="store_true", help="Record that the backup failed.")

    def handle(self, *args, **options):
        Heartbeat.beat(Heartbeat.BACKUP, ok=not options["failed"], detail=options["note"])
        self.stdout.write("Recorded a failed backup." if options["failed"] else "Recorded the backup.")
