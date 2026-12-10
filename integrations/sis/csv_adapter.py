"""CSV / flat-file adapter.

Works with any SIS that can export two files on a schedule: terms.csv and
sections.csv, each with a header row. The columns are listed below (from
integrations/sis/columns.py, which the import page, the downloadable
templates and docs/sis-adapters.md also follow).

Multiple instructors are separated by `;` in the three instructor columns, in the
same order. Dates are YYYY-MM-DD. See sample_data/ for an example.

"""

from __future__ import annotations

import csv
import logging
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.text import slugify

from . import columns
from .base import InstructorRecord, SectionRecord, SISAdapter, SISDataError, TermRecord, outcome_lines

__doc__ += columns.docstring()

log = logging.getLogger(__name__)

REQUIRED = {filename: tuple(c.name for c in cols if c.required) for filename, cols in columns.FILES.items()}


def _date(value: str, where: str = "", column: str = "") -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise SISDataError(
            f"{where}, column {column}: {value!r} is not a date Syllabrary can read. "
            f"Write dates as {columns.DATE_FORMAT}, for example 2027-01-15."
        ) from None


def _code(value: str, where: str, column: str) -> str:
    value = (value or "").strip()
    if value and not columns.is_code(value):
        raise SISDataError(f"{where}: {column} {value!r} may only contain {columns.CODE_CHARS_HELP}.")
    return value


def _split(value: str) -> list[str]:
    return [v.strip() for v in (value or "").split(";")]


def instructor_records(ids: str, names: str, emails: str, where: str = "") -> tuple[list[InstructorRecord], list[str]]:
    """Instructors from the three ;-separated columns, and warnings for any without an ID.

    An instructor with no ID is kept, not dropped: their email becomes the ID,
    or, without an email, a slug of their name. Those IDs change if the email or
    name changes, so a stable SIS person ID is better.
    """
    ids_, names_, emails_ = _split(ids), _split(names), _split(emails)
    count = max(len(ids_), len(names_), len(emails_))
    out, warnings = [], []
    for k in range(count):
        ext = ids_[k] if k < len(ids_) else ""
        name = names_[k] if k < len(names_) else ""
        email = emails_[k] if k < len(emails_) else ""
        if not (ext or name or email):
            continue
        if not ext:
            ext = email.lower() if email else (f"name-{slugify(name)}" if slugify(name) else "")
            if not ext:
                continue
            warnings.append(
                f"{where}: instructor {name or email} has no instructor_ids value, so {ext!r} is used as their ID. "
                "Add a stable SIS person ID if you can."
            )
        out.append(InstructorRecord(external_id=ext[:100], name=name or email or ext, email=email))
    return out, warnings


def term_from_row(r: dict, where: str) -> TermRecord:
    """One terms.csv row (or terms view row), as text values, to a TermRecord."""
    if not (r.get("code") or "").strip():
        raise SISDataError(f"{where}: the code column is empty.")
    code = _code(r["code"], where, "code")
    return TermRecord(
        code=code,
        name=(r.get("name") or "").strip() or code,
        start_date=_date(r.get("start_date", ""), where, "start_date"),
        end_date=_date(r.get("end_date", ""), where, "end_date"),
    )


def section_from_row(r: dict, where: str, row: int | None = None) -> tuple[SectionRecord, list[str]]:
    """One sections.csv row (or sections view row), as text values, to a SectionRecord and any warnings."""
    instructors, warnings = instructor_records(
        r.get("instructor_ids", ""), r.get("instructor_names", ""), r.get("instructor_emails", ""), where
    )
    record = SectionRecord(
        term_code=(r.get("term_code") or "").strip(),
        crn=_code(r.get("crn") or "", where, "crn"),
        subject=(r.get("subject") or "").strip().upper(),
        course_number=(r.get("course_number") or "").strip(),
        section_number=(r.get("section_number") or "").strip(),
        title=(r.get("title") or "").strip(),
        course_title=(r.get("course_title") or "").strip(),
        description=(r.get("description") or "").strip(),
        learning_outcomes=outcome_lines(r.get("learning_outcomes") or ""),
        meeting_times=(r.get("meeting_times") or "").strip(),
        modality=(r.get("modality") or "").strip(),
        instructors=tuple(instructors),
        credits=(r.get("credits") or "").strip(),
        location=(r.get("location") or "").strip(),
        campus=(r.get("campus") or "").strip(),
        start_date=_date(r.get("start_date", ""), where, "start_date"),
        end_date=_date(r.get("end_date", ""), where, "end_date"),
        crosslist_group=(r.get("crosslist_group") or "").strip(),
        source_row=row,
    )
    return record, warnings


def delimiter_for(header_line: str) -> str:
    """Commas, or semicolons (what Excel writes in many non-English locales)."""
    if "," not in header_line and ";" in header_line:
        return ";"
    return ","


class CSVAdapter(SISAdapter):
    name = "csv"
    complete_export = True  # the files are the whole schedule for the terms they list

    def __init__(self, directory: str | Path | None = None, **options):
        super().__init__(**options)
        directory = directory or settings.SIS_CSV_DIR
        if not directory:
            raise ImproperlyConfigured(
                "Set SIS_CSV_DIR to the folder that holds terms.csv and sections.csv (on a Docker install, "
                "SIS_CSV_DIR=/data/schedule), or upload the files from the Import schedule page."
            )
        self.directory = Path(directory)
        self._sections: dict[str, list[SectionRecord]] | None = None
        self.warnings: list[str] = []

    def _rows(self, filename: str):
        """(spreadsheet row number, row) pairs. Row 1 is the header."""
        with open(self.directory / filename, newline="", encoding="utf-8-sig") as fh:
            first = fh.readline()
            fh.seek(0)
            reader = csv.DictReader(fh, delimiter=delimiter_for(first))
            header = {(h or "").strip() for h in reader.fieldnames or []}
            missing = [c for c in REQUIRED[filename] if c not in header]
            if missing:
                raise SISDataError(
                    f"{filename} is missing the column(s) {', '.join(missing)}. The first row must hold the "
                    f"column names ({', '.join(REQUIRED[filename])}, ...), separated by commas."
                )
            for number, row in enumerate(reader, start=2):
                yield number, {(k or "").strip(): (v or "") for k, v in row.items() if not isinstance(v, list)}

    def list_terms(self) -> list[TermRecord]:
        self._sections = None  # read the files afresh on every sync
        return [term_from_row(r, f"terms.csv row {n}") for n, r in self._rows("terms.csv")]

    def _all_sections(self) -> dict[str, list[SectionRecord]]:
        if self._sections is not None:
            return self._sections
        by_term: dict[str, list[SectionRecord]] = {}
        for n, r in self._rows("sections.csv"):
            where = f"sections.csv row {n}"
            if not any((v or "").strip() for v in r.values()):
                continue  # a blank line
            record, warnings = section_from_row(r, where, n)
            for w in warnings:
                log.warning(w)
            self.warnings.extend(warnings)
            by_term.setdefault(record.term_code, []).append(record)
        self._sections = by_term
        return by_term

    def list_sections(self, term_code: str) -> list[SectionRecord]:
        return list(self._all_sections().get(term_code, []))
