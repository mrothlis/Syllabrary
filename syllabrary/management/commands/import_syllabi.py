"""Import a folder of existing syllabi (Word .docx and PDF) for one term.

    python manage.py import_syllabi PATH --term 202702 --report report.csv
    python manage.py import_syllabi PATH --term 202702 --owner admin --commit

Without --commit nothing is saved: the report shows what would happen to each
file. Files are matched to sections by the section IDs (CRNs) in their names,
checked against the course in the name; see docs/importing.md.
"""

import csv
import json
import re
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from syllabrary.docimport.mapping import Aliases
from syllabrary.docimport.matching import DEFAULT_COURSE_NUMBER, DEFAULT_CRN_LABEL, DEFAULT_CRN_PATTERN
from syllabrary.docimport.run import DEFAULT_SENSITIVE, FileResult, Importer, Options, find_files, get_owner
from syllabrary.models import SyllabusTemplate, Term


class Command(BaseCommand):
    help = "Import existing syllabus files (.docx, .pdf) into syllabi for a term. Dry run unless --commit."

    def add_arguments(self, parser):
        parser.add_argument("path", help="A folder (searched with its subfolders) or a single file.")
        parser.add_argument("--term", required=True, help="SIS term code, e.g. 202702.")
        parser.add_argument("--template", help="Template name. Default: the default template.")
        parser.add_argument("--owner", help="Username that owns syllabi whose instructors have no login yet.")
        parser.add_argument(
            "--create-logins",
            action="store_true",
            help="Give each section's SIS instructor a login (with a random password) when they "
            "have none, so they own their syllabus instead of --owner.",
        )
        parser.add_argument("--commit", action="store_true", help="Save the syllabi. Without it, nothing is saved.")
        parser.add_argument(
            "--publish", action="store_true", help="Publish imported syllabi instead of leaving drafts."
        )
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Delete and replace draft syllabi that already exist for the matched sections. Published "
            "syllabi are never deleted (their versions are the public archive); they are skipped and reported.",
        )
        parser.add_argument(
            "--fallback",
            default="additional_policies",
            help="Section key for text with no matching section (default additional_policies). "
            "Use 'none' to leave such text out.",
        )
        parser.add_argument(
            "--description-from",
            choices=["catalog", "file"],
            default="catalog",
            help="Course description from the SIS catalog (default) or from the file's text. "
            "With 'file', the catalog description is still used when the file has none.",
        )
        parser.add_argument("--aliases", help="JSON file of extra heading patterns per section key.")
        parser.add_argument(
            "--crn-pattern",
            default=DEFAULT_CRN_PATTERN,
            help="Regular expression for section IDs in file names and in the text (default: 5 digits).",
        )
        parser.add_argument(
            "--course-pattern",
            default=DEFAULT_COURSE_NUMBER,
            help="Regular expression for the catalog number after the subject "
            "(default: 3 or 4 digits with an optional letter suffix, e.g. 1101, 210, 1107K).",
        )
        parser.add_argument(
            "--crn-label",
            default=DEFAULT_CRN_LABEL,
            help="The word that comes before a section ID inside a syllabus, e.g. 'Class Nbr' (default: CRN).",
        )
        parser.add_argument(
            "--sensitive",
            action="append",
            default=[],
            metavar="REGEX",
            help="Extra pattern for data that must not be imported (repeatable).",
        )
        parser.add_argument("--report", help="Write a CSV report here (headings and counts only, no syllabus text).")

    def handle(
        self,
        path,
        term,
        template=None,
        owner=None,
        commit=False,
        publish=False,
        replace=False,
        fallback="additional_policies",
        aliases=None,
        crn_pattern=DEFAULT_CRN_PATTERN,
        course_pattern=DEFAULT_COURSE_NUMBER,
        crn_label=DEFAULT_CRN_LABEL,
        sensitive=(),
        report=None,
        description_from="catalog",
        create_logins=False,
        **options,
    ):
        source = Path(path)
        if not source.exists():
            raise CommandError(f"{source} does not exist.")
        try:
            term_obj = Term.objects.get(code=term)
        except Term.DoesNotExist as e:
            raise CommandError(f"No term {term}. Sync the schedule first.") from e
        template_obj = (
            SyllabusTemplate.objects.filter(name=template).first() if template else SyllabusTemplate.default()
        )
        if template_obj is None:
            raise CommandError("No such template. Run load_starter_template or name one with --template.")
        try:
            owner_obj = get_owner(owner)
        except Exception as e:
            raise CommandError(f"No user named {owner}.") from e
        try:
            alias_obj = Aliases.load(aliases)
        except (OSError, ValueError) as e:
            raise CommandError(f"Cannot read {aliases}: {e}") from e
        for option, value in (("--crn-pattern", crn_pattern), ("--course-pattern", course_pattern)):
            try:
                re.compile(value)
            except re.error as e:
                raise CommandError(f"{option} is not a valid regular expression: {e}") from e
        patterns = dict(DEFAULT_SENSITIVE)
        patterns.update({f"custom pattern {n}": p for n, p in enumerate(sensitive, start=1)})

        importer = Importer(
            Options(
                term=term_obj,
                template=template_obj,
                owner=owner_obj,
                commit=commit,
                publish=publish and commit,
                replace=replace,
                fallback_key=None if fallback == "none" else fallback,
                aliases=alias_obj,
                crn_pattern=crn_pattern,
                course_pattern=course_pattern,
                crn_label=crn_label,
                sensitive=patterns,
                description_from=description_from,
                create_logins=create_logins,
            )
        )
        files = [source] if source.is_file() else find_files(source)
        results = []
        for n, f in enumerate(files, start=1):
            result = importer.import_file(f)
            result.file = str(f.relative_to(source)) if source.is_dir() else f.name
            results.append(result)
            if options.get("verbosity", 1) > 1:
                self.stdout.write(f"[{n}/{len(files)}] {result.outcome}: {result.file}")

        if report:
            with open(report, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=FileResult.COLUMNS)
                writer.writeheader()
                writer.writerows(r.row() for r in results)
        self._summary(results, commit, report)

    def _summary(self, results, commit, report):
        counts = Counter(r.outcome for r in results)
        self.stdout.write(f"{len(results)} files: " + ", ".join(f"{n} {k}" for k, n in counts.most_common()))
        filled = Counter(t for r in results for t in r.filled)
        if filled:
            self.stdout.write("Sections filled: " + json.dumps(dict(filled.most_common())))
        checks = Counter(c.split(":")[0] for r in results for c in r.checks)
        if checks:
            self.stdout.write("Checks against the SIS: " + json.dumps(dict(checks.most_common())))
        moved = Counter(h for r in results for h in r.fallback)
        if moved:
            self.stdout.write(
                "Most common headings with no section of their own: " + json.dumps(dict(moved.most_common(15)))
            )
        if report:
            self.stdout.write(f"Report: {report}")
        if not commit:
            self.stdout.write(self.style.WARNING("Dry run: nothing was saved. Add --commit to import."))
