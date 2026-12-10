"""The official department table: which department and college own each subject, or one course.

A *source* reads the table and returns one :class:`MappingRow` per subject
(or per course, when a course belongs somewhere other than the rest of its
subject). Sources only read; :mod:`syllabrary.departments` fills the gaps in
Syllabrary's own mapping with them, and never undoes an administrator's choice.

Which column holds what is set with DEPARTMENT_SOURCE_COLUMN_* settings, so IT
can hand over a table or view with its own column names. Column names are
compared without regard to case (Oracle reports them in capitals).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

# Field name -> (setting holding its column name, default column name, required?, what it is)
FIELDS = {
    "subject": ("DEPARTMENT_SOURCE_COLUMN_SUBJECT", "subject", True, "Subject prefix, e.g. ENGL"),
    "course_number": (
        "DEPARTMENT_SOURCE_COLUMN_COURSE_NUMBER",
        "course_number",
        False,
        "Course number, only for a course that belongs to a different department from its subject",
    ),
    "department": ("DEPARTMENT_SOURCE_COLUMN_DEPARTMENT", "department", True, "Department name"),
    "college": ("DEPARTMENT_SOURCE_COLUMN_COLLEGE", "college", False, "College or school name"),
}
LIMITS = {"subject": 10, "course_number": 10, "department": 200, "college": 200}


class DepartmentSourceError(Exception):
    """The department table couldn't be read, or what came back can't be used. Nothing was changed."""


@dataclass(frozen=True)
class MappingRow:
    subject: str
    department: str
    course_number: str = ""
    college: str = ""
    source_row: int = 0  # for error messages: the line or row number in the source

    @property
    def key(self) -> tuple[str, str]:
        return (self.subject, self.course_number)


def column_names() -> dict[str, str]:
    """{field: column name} from the settings (an administrator's choice on the Connections page wins)."""
    from syllabrary import connection_settings as conf

    stored = conf.values([s for s, _, _, _ in FIELDS.values()])
    return {f: (stored.get(s) or d).strip() for f, (s, d, _, _) in FIELDS.items()}


def field_map() -> list[dict]:
    """The columns this source expects and the Syllabrary field each fills, for the admin pages."""
    names = column_names()
    target = {
        "subject": "Department.subjects / CourseDepartment.subject",
        "course_number": "CourseDepartment.number",
        "department": "Department.name (matched by Department.sis_names)",
        "college": "College.name (Department.college)",
    }
    return [
        {"field": f, "column": names[f], "required": required, "meaning": meaning, "fills": target[f]}
        for f, (_, _, required, meaning) in FIELDS.items()
    ]


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def check_columns(keys: list, where: str) -> dict[str, str]:
    """{lowercase column name: column name as given}, or DepartmentSourceError if a needed column is missing."""
    names = column_names()
    lookup = {str(k).strip().lower(): k for k in keys}
    listed = ", ".join(str(k) for k in keys) or "(none)"
    missing = [names[f] for f, (_, _, required, _) in FIELDS.items() if required and names[f].lower() not in lookup]
    if missing:
        raise DepartmentSourceError(
            f"The {where} has no {', '.join(missing)} column. Its columns are: {listed}. Ask IT to add it, or "
            "set the DEPARTMENT_SOURCE_COLUMN_* settings to the columns that hold the subject and department."
        )
    return lookup


def rows_from_records(records: Iterable[Mapping], where: str, first_row: int = 1) -> list[MappingRow]:
    """Turn dictionaries (CSV lines, JSON objects, database rows) into checked rows.

    Raises DepartmentSourceError naming the rows with a bad value, so IT can fix the export.
    """
    names = column_names()
    rows: list[MappingRow] = []
    problems: list[str] = []
    lookup: dict[str, str] | None = None
    seen: dict[tuple[str, str], int] = {}
    for n, record in enumerate(records, start=first_row):
        if lookup is None:
            lookup = check_columns(list(record), where)
        values = {f: _text(record.get(lookup.get(names[f].lower(), ""), "")) for f in FIELDS}
        values["subject"] = values["subject"].upper()
        values["course_number"] = values["course_number"].upper()
        if not any(values.values()):
            continue  # a blank line
        if not values["subject"]:
            problems.append(f"row {n}: the subject is empty")
            continue
        if not values["department"]:
            continue  # a course or subject with no department in the SIS: nothing to fill in
        too_long = [f for f, most in LIMITS.items() if len(values[f]) > most]
        if too_long:
            problems.append(f"row {n}: {', '.join(names[f] for f in too_long)} is too long")
            continue
        key = (values["subject"], values["course_number"])
        if key in seen:
            what = " ".join(k for k in key if k)
            problems.append(f"row {n}: {what} is also on row {seen[key]}")
            continue
        seen[key] = n
        rows.append(MappingRow(source_row=n, **values))
    if problems:
        shown = "; ".join(problems[:15]) + (f"; and {len(problems) - 15} more" if len(problems) > 15 else "")
        raise DepartmentSourceError(f"Nothing was changed. Fix these in the {where} and try again: {shown}.")
    return rows


class DepartmentSource:
    """Reads the department table. Subclasses set ``name`` and implement ``read()``."""

    name = ""
    label = ""  # shown on the admin pages, e.g. "a CSV file"

    def read(self) -> list[MappingRow]:
        raise NotImplementedError

    @property
    def page_refresh(self) -> bool:
        """False when reading takes too long for a web request (then only sync_sis / sync_departments read it)."""
        return True

    def describe(self) -> str:
        """Where the data comes from, for the admin pages (never with a password in it)."""
        return self.label or self.name
