"""The columns of terms.csv and sections.csv, in one place.

The CSV adapter, the web import form, the downloadable CSV templates and the
column tables in docs/sis-adapters.md all follow these lists (a test checks
the docs). Change a column here and everything else follows.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Term codes and section IDs end up in web addresses (/s/TERM/SECTION/) and in
# the LMS link parameter (TERM:SECTION), so they are kept to safe characters.
CODE_CHARS = re.compile(r"[A-Za-z0-9._\-]+")
CODE_CHARS_HELP = "letters, digits, hyphens (-), underscores (_) and full stops (.)"
DATE_FORMAT = "YYYY-MM-DD"


@dataclass(frozen=True)
class Column:
    name: str
    required: bool
    meaning: str
    example: str
    max_length: int | None = None  # None: no limit (dates and long text)


TERM_COLUMNS = [
    Column(
        "code",
        True,
        f"The term code from your SIS. Any text made of {CODE_CHARS_HELP}.",
        "2027SP",
        20,
    ),
    Column("name", True, "The term's name as students see it.", "Spring 2027", 100),
    Column("start_date", False, f"First day of the term, {DATE_FORMAT}. Used to put terms in order.", "2027-01-11"),
    Column("end_date", False, f"Last day of the term, {DATE_FORMAT}.", "2027-05-07"),
]

SECTION_COLUMNS = [
    Column("term_code", True, "The term this section is in. Must match a code in terms.csv.", "2027SP", 20),
    Column(
        "crn",
        True,
        f"The section ID: the number or code that identifies one class section. Unique within a term. "
        f"Banner calls it a CRN. {CODE_CHARS_HELP.capitalize()} only.",
        "40123",
        20,
    ),
    Column("subject", True, "The subject prefix.", "HIST", 10),
    Column("course_number", True, "The catalog number.", "1110", 10),
    Column("section_number", True, "The section number students see.", "01", 10),
    Column("title", True, "The section's title. For a topics course, the topic.", "World History to 1500", 200),
    Column(
        "course_title",
        False,
        "The course's catalog title, when it differs from section titles (topics courses). Leave blank to use title.",
        "World History to 1500",
        200,
    ),
    Column("description", False, "The catalog description.", "A survey of world civilizations to 1500."),
    Column(
        "learning_outcomes",
        False,
        "The course's official learning outcomes, separated by | (a vertical bar).",
        "Describe major civilizations | Analyze primary sources",
    ),
    Column("meeting_times", False, "Days and times, as you want students to see them.", "MWF 9:00-9:50", 300),
    Column("modality", False, "How the class meets.", "In person", 100),
    Column(
        "instructor_ids",
        False,
        "Each instructor's ID from the SIS, stable and unique per person. Several are separated by ;. "
        "If blank, the email (or else the name) is used instead.",
        "P1001",
        100,
    ),
    Column("instructor_names", False, "Instructor names, in the same order as instructor_ids.", "Riley Example", 200),
    Column(
        "instructor_emails",
        False,
        "Instructor emails, in the same order. Never shown publicly.",
        "riley.example@example.edu",
        254,
    ),
    Column("credits", False, "Credit hours.", "3", 20),
    Column("location", False, "Building and room.", "Example Hall 104", 200),
    Column("campus", False, "Campus or site.", "Main Campus", 100),
    Column("start_date", False, f"First class day if it differs from the term, {DATE_FORMAT}.", "2027-01-11"),
    Column("end_date", False, f"Last class day, {DATE_FORMAT}.", "2027-05-07"),
    Column(
        "crosslist_group",
        False,
        "Any shared value that marks sections in the same term as one class listed under several courses.",
        "XL-HIST-ARTH",
        50,
    ),
]

FILES = {"terms.csv": TERM_COLUMNS, "sections.csv": SECTION_COLUMNS}

# Two fictional example rows per file for the downloadable templates.
EXAMPLE_ROWS = {
    "terms.csv": [
        {"code": "2027SP", "name": "Spring 2027", "start_date": "2027-01-11", "end_date": "2027-05-07"},
        {"code": "2027FA", "name": "Fall 2027", "start_date": "2027-08-16", "end_date": "2027-12-10"},
    ],
    "sections.csv": [
        {
            "term_code": "2027SP",
            "crn": "40123",
            "subject": "HIST",
            "course_number": "1110",
            "section_number": "01",
            "title": "World History to 1500",
            "description": "A survey of world civilizations to 1500.",
            "learning_outcomes": "Describe major civilizations | Analyze primary sources",
            "meeting_times": "MWF 9:00-9:50",
            "modality": "In person",
            "instructor_ids": "P1001",
            "instructor_names": "Riley Example",
            "instructor_emails": "riley.example@example.edu",
            "credits": "3",
            "location": "Example Hall 104",
            "campus": "Main Campus",
        },
        {
            "term_code": "2027SP",
            "crn": "40188",
            "subject": "ENGL",
            "course_number": "2900",
            "section_number": "W1",
            "title": "Topics in Literature: Science Fiction",
            "course_title": "Topics in Literature",
            "modality": "Online",
            "instructor_ids": "P1002;P1003",
            "instructor_names": "Casey Sample;Morgan Demo",
            "instructor_emails": "casey.sample@example.edu;morgan.demo@example.edu",
            "credits": "3",
            "campus": "Online",
            "start_date": "2027-01-11",
            "end_date": "2027-03-05",
        },
    ],
}


def names(filename: str) -> list[str]:
    return [c.name for c in FILES[filename]]


def required(filename: str) -> set[str]:
    return {c.name for c in FILES[filename] if c.required}


def summary(filename: str) -> str:
    """'Required: a, b. Optional: c, d.' for help text."""
    cols = FILES[filename]
    req = ", ".join(c.name for c in cols if c.required)
    opt = ", ".join(c.name for c in cols if not c.required)
    return f"Required columns: {req}. Optional: {opt}."


def is_code(value: str) -> bool:
    """True when a term code or section ID uses only the allowed characters."""
    return bool(CODE_CHARS.fullmatch(value))


def docstring() -> str:
    """The column lists as plain text, for the CSV adapter's documentation."""
    lines = []
    for filename, cols in FILES.items():
        lines.append(f"{filename}:")
        for c in cols:
            lines.append(f"  {c.name:<18} {'required' if c.required else 'optional'}  {c.meaning}")
    return "\n".join(lines)
