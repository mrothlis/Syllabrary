"""Refresh the instructor directory now (sync_sis also does this after every schedule sync)."""

from django.core.management.base import BaseCommand, CommandError

from integrations.directory.registry import configured
from syllabrary import directory
from syllabrary.models import DirectoryRefresh


def run_refresh(command: BaseCommand, trigger: str, allow_drop: bool = False) -> str:
    """Refresh, print what happened, and return the error ('' if it worked)."""
    run = directory.refresh(trigger=trigger, allow_drop=allow_drop)
    if run.status == DirectoryRefresh.FAILED:
        command.stderr.write(command.style.ERROR(f"Instructor directory: {run.error}"))
        if run.linked or run.emails_updated:
            command.stdout.write(f"Matched {run.linked} instructors using the rows saved last time.")
        return f"Instructor directory: {run.error}"
    command.stdout.write(
        command.style.SUCCESS(
            f"Instructor directory: read {run.rows} people ({run.added} new, {run.changed} changed, "
            f"{run.deactivated} left). Matched {run.linked} more instructors; updated {run.emails_updated} "
            f"emails. {run.unmatched + run.ambiguous} instructors without a match "
            f"({run.ambiguous} with a possible match to check)."
        )
    )
    for warning in run.warnings:
        command.stderr.write(command.style.WARNING(f"Warning: {warning}"))
    return ""


class Command(BaseCommand):
    help = (
        "Read the instructor directory (INSTRUCTOR_DIRECTORY_SOURCE), save it, and match it to the instructors "
        "in the schedule. sync_sis runs this after every schedule sync; run it by hand to test the setup."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--allow-drop",
            action="store_true",
            help="Mark people missing from the directory as having left even when that is more than a fifth "
            "of them (or everyone).",
        )
        parser.add_argument(
            "--check",
            action="store_true",
            help="Only read the directory and report what is in it. Saves nothing.",
        )

    def handle(self, *args, allow_drop=False, check=False, **options):
        if not configured():
            raise CommandError(
                "No instructor directory is set up. Set INSTRUCTOR_DIRECTORY_SOURCE and the settings for it "
                "(see docs/instructor-directory.md)."
            )
        if check:
            return self._check()
        error = run_refresh(self, trigger="sync_directory", allow_drop=allow_drop)
        if error:
            raise CommandError(error)

    def _check(self):
        from integrations.directory.base import DirectoryError
        from integrations.directory.registry import get_source

        try:
            source = get_source()
            rows = source.read()
        except DirectoryError as exc:
            raise CommandError(str(exc)) from exc
        with_email = sum(1 for r in rows if r.email)
        with_sso = sum(1 for r in rows if r.sso_id)
        self.stdout.write(
            self.style.SUCCESS(
                f"Read {len(rows)} people from {source.describe()}: {with_email} with an email, "
                f"{with_sso} with a sign-in ID. Nothing was saved."
            )
        )
        if rows:
            r = rows[0]
            self.stdout.write(
                f"First row: instructor ID {r.institution_id}, email {r.email or '(blank)'}, "
                f"sign-in ID {r.sso_id or '(blank)'}, name {r.name or (r.first_name + ' ' + r.last_name).strip() or '(blank)'}."
            )
