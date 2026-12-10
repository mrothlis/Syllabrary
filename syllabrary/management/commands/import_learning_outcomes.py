"""Load each course's official learning outcomes from a CSV file.

Use this when the SIS doesn't publish learning outcomes (Banner sites can turn
on BANNER_SSB_OUTCOMES instead), or to correct them. New syllabi for a course
start with its outcomes in the Learning outcomes section; run
`prefill_drafts` to add them to drafts that already exist.

Columns:
  subject            course prefix, e.g. ENGL
  number             course number, e.g. 1101 (course_number also works)
  learning_outcomes  the outcomes: one per line inside the cell, or separated
                     by " | ". Numbers and bullets are removed.

Courses not in the database (sync the schedule first) are reported and skipped.
A blank learning_outcomes cell clears that course's outcomes only with --clear-blank.
"""

import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from integrations.sis.base import outcome_lines
from syllabrary.models import Course


class Command(BaseCommand):
    help = "Load course learning outcomes from a CSV (subject, number, learning_outcomes)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--dry-run", action="store_true", help="Report what would change without saving.")
        parser.add_argument(
            "--clear-blank", action="store_true", help="A blank learning_outcomes cell removes the course's outcomes."
        )

    def handle(self, csv_path, dry_run=False, clear_blank=False, **options):
        try:
            with open(csv_path, newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh))
        except OSError as e:
            raise CommandError(f"Cannot read {csv_path}: {e}") from e
        if not rows:
            raise CommandError("The CSV has no rows.")
        columns = {c.strip().lower() for c in rows[0]}
        missing = {"subject", "learning_outcomes"} - columns
        if missing or not columns & {"number", "course_number"}:
            raise CommandError("The CSV needs columns: subject, number (or course_number), learning_outcomes.")

        courses = {(c.subject.upper(), c.number.upper()): c for c in Course.objects.all()}
        changed, same, unknown, skipped = 0, 0, [], 0
        with transaction.atomic():
            for row in rows:
                row = {k.strip().lower(): (v or "") for k, v in row.items() if k}
                subject = row["subject"].strip().upper()
                number = (row.get("number") or row.get("course_number") or "").strip().upper()
                course = courses.get((subject, number))
                if course is None:
                    unknown.append(f"{subject} {number}".strip())
                    continue
                outcomes = outcome_lines(row["learning_outcomes"])
                if not outcomes and not clear_blank:
                    skipped += 1
                    continue
                if course.learning_outcomes == outcomes:
                    same += 1
                    continue
                course.learning_outcomes = outcomes
                if not dry_run:
                    course.save(update_fields=["learning_outcomes"])
                changed += 1
            if dry_run:
                transaction.set_rollback(True)

        verb = "Would update" if dry_run else "Updated"
        self.stdout.write(
            self.style.SUCCESS(f"{verb} {changed} courses; {same} already matched; {skipped} blank rows skipped.")
        )
        if unknown:
            self.stdout.write(
                self.style.WARNING(
                    f"{len(unknown)} courses aren't in the database (sync the schedule first): "
                    + ", ".join(sorted(set(unknown))[:20])
                    + (" ..." if len(set(unknown)) > 20 else "")
                )
            )
