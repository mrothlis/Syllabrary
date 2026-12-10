"""Read the class schedule straight from two read-only database views (SIS_ADAPTER=sql).

Campus IT creates two views (or saved queries) in the SIS's reporting
database, with the same columns as terms.csv and sections.csv (see
integrations/sis/columns.py and docs/sis-adapters.md), and gives Syllabrary a
read-only account that can read only those views. Every sync reads them
afresh, so there is no file to export, copy or upload.

SIS_DATABASE_URL     how to reach the database, in the same form as DATABASE_URL:
    oracle://user:password@host:1521/SERVICE_NAME     (Banner, Colleague on Oracle;
                                                       pip install -r requirements-oracle.txt)
    mssql://user:password@host:1433/database          (pip install -r requirements-sqlserver.txt)
    postgres://user:password@host:5432/database
    mysql://user:password@host:3306/database          (pip install -r requirements-mysql.txt)
SIS_TERMS_QUERY      the SELECT for terms (default: every row of syllabrary_terms)
SIS_SECTIONS_QUERY   the SELECT for sections (default: every row of syllabrary_sections)

Syllabrary refuses anything but a single SELECT and rolls back after reading,
so it never changes the SIS database.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from integrations.directory.sql_source import check_query, database_settings, describe_view, read_records

from . import columns
from .base import SectionRecord, SISAdapter, SISDataError, TermRecord
from .csv_adapter import REQUIRED, section_from_row, term_from_row

log = logging.getLogger(__name__)

DEFAULT_TERMS_QUERY = "SELECT * FROM syllabrary_terms"
DEFAULT_SECTIONS_QUERY = "SELECT * FROM syllabrary_sections"


def _text(value) -> str:
    """A database value as the text a CSV cell would hold."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        value = value.normalize()
        return format(value, "f")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if hasattr(value, "read"):  # Oracle CLOB
        value = value.read()
    return str(value)


def _rows(columns_found: list[str], records: list[dict], what: str) -> list[dict]:
    """Rows with lower-case column names (Oracle returns them in capitals) and text values."""
    names = {c: c.strip().lower() for c in columns_found}
    filename = f"{what}.csv"
    missing = [c for c in REQUIRED[filename] if c not in names.values()]
    if missing:
        raise SISDataError(
            f"The {what} view is missing the column(s) {', '.join(missing)}. Its columns must be named like "
            f"{filename} ({', '.join(REQUIRED[filename])}, ...); see docs/sis-adapters.md."
        )
    return [{names[k]: _text(v) for k, v in r.items()} for r in records]


class SQLAdapter(SISAdapter):
    name = "sql"
    complete_export = True  # the views list exactly the terms they cover, like the CSV files

    def __init__(
        self, url: str | None = None, terms_query: str | None = None, sections_query: str | None = None, **options
    ):
        super().__init__(**options)
        self.url = (url if url is not None else settings.SIS_DATABASE_URL).strip()
        terms = terms_query if terms_query is not None else settings.SIS_TERMS_QUERY
        sections = sections_query if sections_query is not None else settings.SIS_SECTIONS_QUERY
        self.terms_query = (terms or "").strip() or DEFAULT_TERMS_QUERY
        self.sections_query = (sections or "").strip() or DEFAULT_SECTIONS_QUERY
        if not self.url:
            raise ImproperlyConfigured(
                "SIS_DATABASE_URL is empty. Set it to the read-only database account campus IT gave you "
                "(see docs/sis-adapters.md)."
            )
        self._sections: dict[str, list[SectionRecord]] | None = None
        self.warnings: list[str] = []

    def describe(self) -> str:
        return describe_view(database_settings(self.url, "SIS_DATABASE_URL", SISDataError))

    def _read(self, query: str, setting: str, what: str) -> list[dict]:
        query = check_query(query, setting, SISDataError)
        found, records = read_records(self.url, query, "SIS", SISDataError, "SIS")
        return _rows(found, records, what)

    def list_terms(self) -> list[TermRecord]:
        self._sections = None  # read the views afresh on every sync
        rows = self._read(self.terms_query, "SIS_TERMS_QUERY", "terms")
        return [term_from_row(r, f"terms view row {n}") for n, r in enumerate(rows, start=1)]

    def _all_sections(self) -> dict[str, list[SectionRecord]]:
        if self._sections is not None:
            return self._sections
        by_term: dict[str, list[SectionRecord]] = {}
        rows = self._read(self.sections_query, "SIS_SECTIONS_QUERY", "sections")
        for n, r in enumerate(rows, start=1):
            if not any(v.strip() for v in r.values()):
                continue
            where = f"sections view row {n} ({r.get('term_code', '')} {r.get('crn', '')})".replace(" ()", "")
            record, warnings = section_from_row(r, where)
            for w in warnings:
                log.warning(w)
            self.warnings.extend(warnings)
            by_term.setdefault(record.term_code, []).append(record)
        self._sections = by_term
        return by_term

    def list_sections(self, term_code: str) -> list[SectionRecord]:
        return list(self._all_sections().get(term_code, []))


__doc__ += columns.docstring()
