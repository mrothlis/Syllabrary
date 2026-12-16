"""Tell Syllabrary a backup was made, so the Site check page and health alerts know.

The bundled backup commands (syllabrary.sh backup and the Linux service's
nightly backup) run this for you. If another tool backs up the database (a
database team's job, a cloud platform), have it run this afterwards, or set
BACKUP_MAX_AGE_HOURS=0 to stop the check.
"""

from django.core.management.base import BaseCommand

from syllabrary.models import Heartbeat


class Command(BaseCommand):
    help = "Record a backup, its offsite copy, or a restore test (failed, with --failed)."

    def add_arguments(self, parser):
        parser.add_argument("--note", default="", help="A short note shown on the Site check page, e.g. the file name.")
        parser.add_argument("--failed", action="store_true", help="Record that it failed.")
        what = parser.add_mutually_exclusive_group()
        what.add_argument("--offsite", action="store_true", help="Record the offsite copy of a backup instead.")
        what.add_argument("--verified", action="store_true", help="Record a restore test (verify-backup) instead.")

    def handle(self, *args, **options):
        if options["offsite"]:
            key, name = Heartbeat.BACKUP_OFFSITE, "offsite copy"
        elif options["verified"]:
            key, name = Heartbeat.BACKUP_VERIFIED, "restore test"
        else:
            key, name = Heartbeat.BACKUP, "backup"
        Heartbeat.beat(key, ok=not options["failed"], detail=options["note"])
        self.stdout.write(f"Recorded a failed {name}." if options["failed"] else f"Recorded the {name}.")
