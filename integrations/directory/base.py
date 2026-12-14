"""The instructor directory: the IT department's table of who each instructor is.

A *source* reads the table and returns one :class:`DirectoryRow` per person.
Sources only read; :mod:`syllabrary.directory` saves the rows and matches
them to the instructors in the class schedule.

Which column holds what is set with INSTRUCTOR_DIRECTORY_COLUMN_* settings,
so IT can hand over a table or view with its own column names. Column names
are compared without regard to case (Oracle reports them in capitals).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

# Field name -> (setting holding its column name, default column name, required?)
FIELDS = {
    "institution_id": ("INSTRUCTOR_DIRECTORY_COLUMN_ID", "instructor_id", True),
    "email": ("INSTRUCTOR_DIRECTORY_COLUMN_EMAIL", "email", False),
    "sso_id": ("INSTRUCTOR_DIRECTORY_COLUMN_SSO_ID", "sso_id", False),
    "first_name": ("INSTRUCTOR_DIRECTORY_COLUMN_FIRST_NAME", "first_name", False),
    "last_name": ("INSTRUCTOR_DIRECTORY_COLUMN_LAST_NAME", "last_name", False),
    "name": ("INSTRUCTOR_DIRECTORY_COLUMN_NAME", "name", False),
}
LIMITS = {"institution_id": 100, "email": 254, "sso_id": 255, "first_name": 150, "last_name": 150, "name": 200}


class DirectoryError(Exception):
    """The directory couldn't be read, or what came back can't be used. Nothing was saved."""


@dataclass(frozen=True)
class DirectoryRow:
    institution_id: str
    email: str = ""
    sso_id: str = ""
    first_name: str = ""
    last_name: str = ""
    name: str = ""
    source_row: int = 0  # for error messages: the line or row number in the source


def column_names() -> dict[str, str]:
    """{field: column name} from the settings."""
    from syllabrary import connection_settings as conf

    stored = conf.values([s for s, _, _ in FIELDS.values()])
    return {f: (stored.get(s) or d).strip() for f, (s, d, _) in FIELDS.items()}


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # an ID read as a number from a spreadsheet or database
    return str(value).strip()


def check_columns(keys: list, where: str) -> dict[str, str]:
    """{lowercase column name: column name as given}, or DirectoryError if a needed column is missing."""
    names = column_names()
    lookup = {str(k).strip().lower(): k for k in keys}
    listed = ", ".join(str(k) for k in keys) or "(none)"
    missing = [names[f] for f, (_, _, required) in FIELDS.items() if required and names[f].lower() not in lookup]
    if missing:
        raise DirectoryError(
            f"The {where} has no {', '.join(missing)} column. Its columns are: {listed}. Ask IT to add it, or "
            "set INSTRUCTOR_DIRECTORY_COLUMN_ID to the column that holds the instructor ID."
        )
    if not any(names[f].lower() in lookup for f in ("email", "sso_id")):
        raise DirectoryError(
            f"The {where} has neither an email column ({names['email']}) nor a sign-in ID column "
            f"({names['sso_id']}), so it can't help match single sign-on. Its columns are: {listed}. "
            "Check the INSTRUCTOR_DIRECTORY_COLUMN_* settings."
        )
    return lookup


def rows_from_records(records: Iterable[Mapping], where: str, first_row: int = 1) -> list[DirectoryRow]:
    """Turn dictionaries (CSV lines, JSON objects, database rows) into checked rows.

    Raises DirectoryError naming the missing column, or the rows with a bad
    value, so IT can fix the export.
    """
    names = column_names()
    rows: list[DirectoryRow] = []
    problems: list[str] = []
    lookup: dict[str, str] | None = None
    seen: dict[str, int] = {}
    for n, record in enumerate(records, start=first_row):
        if lookup is None:
            lookup = check_columns(list(record), where)
        values = {f: _text(record.get(lookup.get(names[f].lower(), ""), "")) for f in FIELDS}
        if not values["institution_id"]:
            problems.append(f"row {n}: the instructor ID is empty")
            continue
        if values["email"]:
            values["email"] = values["email"].lower()
            try:
                validate_email(values["email"])
            except ValidationError:
                problems.append(f"row {n}: {values['email'][:60]!r} is not an email address")
                continue
        too_long = [f for f, most in LIMITS.items() if len(values[f]) > most]
        if too_long:
            problems.append(f"row {n}: {', '.join(names[f] for f in too_long)} is too long")
            continue
        if values["institution_id"] in seen:
            problems.append(
                f"row {n}: instructor ID {values['institution_id']} is also on row {seen[values['institution_id']]}"
            )
            continue
        seen[values["institution_id"]] = n
        rows.append(DirectoryRow(source_row=n, **values))
    if problems:
        shown = "; ".join(problems[:15]) + (f"; and {len(problems) - 15} more" if len(problems) > 15 else "")
        raise DirectoryError(f"Nothing was saved. Fix these in the {where} and try again: {shown}.")
    return rows


class DirectorySource:
    """Reads the instructor directory. Subclasses set ``name`` and implement ``read()``."""

    name = ""
    label = ""  # shown on the admin pages, e.g. "a CSV file"

    def read(self) -> list[DirectoryRow]:
        raise NotImplementedError

    def describe(self) -> str:
        """Where the data comes from, for the admin pages (never with a password in it)."""
        return self.label or self.name
