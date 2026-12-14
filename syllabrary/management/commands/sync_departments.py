"""Read the official department table now (sync_sis also does this after every schedule sync)."""

from django.core.management.base import BaseCommand, CommandError

from integrations.departments.base import DepartmentSourceError
from integrations.departments.registry import configured, get_source, source_name
from syllabrary import departments
from syllabrary.models import DepartmentRefresh


def run_refresh(command: BaseCommand, trigger: str, term: str | None = None) -> str:
    """Refresh, print what happened, and return the error ('' if it worked)."""
    source = get_source(term=term) if source_name() == "sis" else None
    run = departments.refresh(trigger=trigger, source=source)
    if run.status == DepartmentRefresh.FAILED:
        command.stderr.write(command.style.ERROR(f"Department table: {run.error}"))
        return f"Department table: {run.error}"
    command.stdout.write(
        command.style.SUCCESS(
            f"Department table: read {run.rows} rows. Added {run.subjects_added} subjects and {run.courses_added} "
            f"single courses to departments ({run.new_departments} new departments, {run.new_colleges} new "
            f"colleges or schools). {run.differs} rows differ from choices made on the Departments page; "
            "those were left as they are."
        )
    )
    for warning in run.warnings:
        command.stderr.write(command.style.WARNING(f"Warning: {warning}"))
    return ""


class Command(BaseCommand):
    help = (
        "Read the official department table (DEPARTMENT_SOURCE: the SIS course catalog by default, or the IT department's "
        "table) and fill the gaps: subjects with no department go to the department the table names. Never "
        "moves a subject or course an administrator placed, and never changes chairs. sync_sis runs this after "
        "every schedule sync."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--term", help="DEPARTMENT_SOURCE=sis: the term whose catalog to read. Default: the latest."
        )
        parser.add_argument("--dry-run", action="store_true", help="Show what would change, and change nothing.")

    def handle(self, *args, term=None, dry_run=False, **options):
        if not configured():
            raise CommandError(
                "No department table is set up, or the SIS adapter can't say which department owns a subject. "
                "Set DEPARTMENT_SOURCE (see docs/departments.md), upload a CSV on the Departments page, or place "
                "subjects by hand there."
            )
        if not dry_run:
            error = run_refresh(self, "sync_departments", term)
            if error:
                raise CommandError(error)
            return
        try:
            source = get_source(term=term) if source_name() == "sis" else get_source()
            result = departments.refresh(source=source, dry_run=True)
        except DepartmentSourceError as exc:
            raise CommandError(str(exc)) from exc
        for change in result.changes:
            self.stdout.write("  " + ", ".join(f"{k}: {v}" for k, v in change.items()))
        self.stdout.write(
            self.style.SUCCESS(
                f"Would add {result.subjects_added} subjects and {result.courses_added} single courses "
                f"({result.new_departments} new departments, {result.new_colleges} new colleges or schools). "
                f"{result.differs} rows differ from choices already made and would be left alone. Nothing was saved."
            )
        )
