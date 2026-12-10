"""The SIS adapter interface.

An adapter reads course schedule data from a student information system and
returns plain dataclasses. It never writes to the SIS and never touches the
database; `syllabrary.sync` saves what it returns.

To add an SIS, subclass `SISAdapter` in your own package and register it under
the `syllabrary.sis_adapters` entry-point group (see pyproject.toml).
"""

from __future__ import annotations

import abc
import html
import re
from dataclasses import dataclass, field
from datetime import date

# A leading list marker: "1.", "1)", "(a)", "-", "*", "•", "SLO1:", "Learning Outcome #2:", "LO 3 -".
_MARKER = re.compile(
    r"^\s*(?:[-*\u2022\u25aa\u25cf\u00b7]+|\(?\d{1,2}[.)]|\(?[a-z][.)]|"
    r"(?:(?:student |course )?learning (?:outcome|objective)s?|s?lo)\s*#?\s*\d{1,2}\s*[.:)\-]?)\s*",
    re.I,
)


def outcome_lines(text: str) -> str:
    """Normalize learning outcomes to one outcome per line, without numbers or bullets.

    Accepts plain text with one outcome per line, outcomes separated by " | ",
    or a paragraph with inline bullets or numbers ("1. Explain ... 2. Describe ...").
    """
    text = html.unescape(text or "").replace("\r", "")
    text = re.sub(r"\s*\|\s*", "\n", text)
    text = re.sub(r"\s+(?=[\u2022\u25aa\u25cf]\s)", "\n", text)  # inline bullets
    if "\n" not in text.strip():  # "1. One. 2. Two." on one line
        text = re.sub(r"(?<=[.;:])\s+(?=\d{1,2}[.)]\s)", "\n", text)
        text = re.sub(r"\s+(?=(?:s?lo|learning (?:outcome|objective))\s*#?\s*\d{1,2}\b)", "\n", text, flags=re.I)
    lines = []
    for line in text.split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        bare = _MARKER.sub("", line, count=1).strip()
        if bare:
            lines.append(bare)
    return "\n".join(lines)


@dataclass(frozen=True)
class TermRecord:
    code: str
    name: str
    start_date: date | None = None
    end_date: date | None = None


@dataclass(frozen=True)
class InstructorRecord:
    external_id: str
    name: str
    email: str = ""


@dataclass(frozen=True)
class SectionRecord:
    term_code: str
    crn: str
    subject: str
    course_number: str
    section_number: str
    title: str
    description: str = ""
    learning_outcomes: str = ""  # one outcome per line; course-level, like description
    meeting_times: str = ""
    modality: str = ""
    instructors: tuple[InstructorRecord, ...] = field(default_factory=tuple)
    credits: str = ""
    location: str = ""
    campus: str = ""
    start_date: date | None = None
    end_date: date | None = None
    course_title: str = ""  # the catalog title when sections have their own (topics courses); blank: use title
    crosslist_group: str = ""  # sections in a term sharing this value are one cross-listed class
    #: Where the record came from in a file (the spreadsheet row number), for error messages.
    source_row: int | None = field(default=None, compare=False)


class SISDataError(ValueError):
    """The schedule data can't be used as it is; the message says what to fix, in plain words."""


@dataclass(frozen=True)
class DepartmentRecord:
    """The department (and optionally college or school) that owns a subject."""

    subject: str
    department: str
    college: str = ""


class SISAdapter(abc.ABC):
    """Read-only access to terms and sections in a student information system."""

    #: Short name used in the SIS_ADAPTER setting.
    name: str = ""

    #: True when list_terms() returns exactly the terms the data covers (a file export):
    #: every term it lists is synced. False for live systems that list every term they
    #: have ever offered: by default only terms that have not ended are synced.
    complete_export: bool = False

    #: True when the adapter fetches course descriptions (so the sync can report them).
    fetches_descriptions: bool = False

    def __init__(self, **options):
        self.options = options

    # Adapters that fetch course descriptions separately (one request per course)
    # can call this to skip courses whose description is still fresh. The sync
    # replaces it with a check against the database.
    def wants_description(self, subject: str, number: str) -> bool:
        return True

    # The same, for course learning outcomes.
    def wants_outcomes(self, subject: str, number: str) -> bool:
        return True

    @abc.abstractmethod
    def list_terms(self) -> list[TermRecord]:
        """Terms the SIS currently offers (past, current and upcoming)."""

    @abc.abstractmethod
    def list_sections(self, term_code: str) -> list[SectionRecord]:
        """Every section scheduled in a term."""

    def get_section(self, term_code: str, crn: str) -> SectionRecord | None:
        """One section. Adapters with a direct lookup should override this."""
        return next((s for s in self.list_sections(term_code) if s.crn == crn), None)

    def list_instructors(self, term_code: str, crn: str) -> list[InstructorRecord]:
        section = self.get_section(term_code, crn)
        return list(section.instructors) if section else []

    def list_departments(self, term_code: str) -> list[DepartmentRecord]:
        """Which department and college own each subject. Optional: adapters
        that can't tell return an empty list, and departments are set up by hand."""
        return []
