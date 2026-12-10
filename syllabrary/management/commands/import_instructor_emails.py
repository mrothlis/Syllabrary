"""Add email addresses to instructors that the SIS sync brought in without one.

Some SIS sources (for example Banner's public class search) do not publish
instructor emails. Emails let Syllabrary name each instructor's login after
their email address and, later, match single sign-on accounts.

Input is a CSV file with an `email` column and at least one of:
  external_id  the SIS person ID (best: exact match)
  name         the person's name as "First Last" or "Last, First"

Rows are matched by external_id first, then by name. A name that matches more
than one instructor is skipped and reported, never guessed.
"""

import csv
import re
import unicodedata

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from syllabrary.models import Instructor


def name_key(value: str) -> str:
    """Normalize a name so 'Doe, Riley J.' and 'Riley Doe' compare equal."""
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    if value.count(",") == 1:
        last, first = value.split(",")
        value = f"{first} {last}"
    words = [w for w in re.split(r"[^a-z'-]+", value) if w]
    words = [w for w in words if len(w) > 1]  # drop middle initials
    return f"{words[0]} {words[-1]}" if len(words) >= 2 else " ".join(words)


class Command(BaseCommand):
    help = "Fill in instructor emails from a CSV (external_id and/or name, email)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--overwrite", action="store_true", help="Replace emails that are already set.")
        parser.add_argument("--dry-run", action="store_true", help="Report matches without saving.")

    def handle(self, csv_path, overwrite=False, dry_run=False, **options):
        try:
            with open(csv_path, newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh))
        except OSError as e:
            raise CommandError(f"Cannot read {csv_path}: {e}") from e
        if rows and "email" not in rows[0]:
            raise CommandError("The CSV needs an 'email' column.")

        instructors = list(Instructor.objects.all())
        by_id = {i.external_id: i for i in instructors}
        by_name: dict[str, list[Instructor]] = {}
        for i in instructors:
            by_name.setdefault(name_key(i.name), []).append(i)

        updated, unmatched, ambiguous, invalid, kept = [], [], [], [], 0
        for row in rows:
            email = (row.get("email") or "").strip().lower()
            label = (row.get("name") or row.get("external_id") or "").strip()
            try:
                validate_email(email)
            except ValidationError:
                invalid.append(label or email)
                continue
            inst = by_id.get((row.get("external_id") or "").strip())
            if inst is None and row.get("name"):
                matches = by_name.get(name_key(row["name"]), [])
                if len(matches) > 1:
                    ambiguous.append(label)
                    continue
                inst = matches[0] if matches else None
            if inst is None:
                unmatched.append(label)
                continue
            if inst.email == email:
                continue
            if inst.email and not overwrite:
                kept += 1
                continue
            inst.email = email
            updated.append(inst)

        if not dry_run:
            with transaction.atomic():
                Instructor.objects.bulk_update(updated, ["email"])

        verb = "Would update" if dry_run else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{verb} {len(updated)} instructor emails."))
        if kept:
            self.stdout.write(f"Kept {kept} existing emails (use --overwrite to replace them).")
        for title, items in (
            ("No matching instructor", unmatched),
            ("Name matches more than one instructor; add external_id", ambiguous),
            ("Not a valid email", invalid),
        ):
            if items:
                self.stdout.write(
                    self.style.WARNING(
                        f"{title} ({len(items)}): " + "; ".join(items[:20]) + (" ..." if len(items) > 20 else "")
                    )
                )
        missing = Instructor.objects.filter(email="").count()
        self.stdout.write(f"Instructors still without an email: {missing}.")
