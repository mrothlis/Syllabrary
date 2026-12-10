"""The built-in department table sources.

DEPARTMENT_SOURCE=
    sis    (the default) the SIS adapter's course catalog, for example the public
           Banner class search's course catalog, which names each course's
           department and college. Nothing to set up.
    csv    a CSV file on the server or at an https:// address (DEPARTMENT_SOURCE_LOCATION)
    json   JSON from an https:// address or file (DEPARTMENT_SOURCE_JSON_KEY if the list is nested)
    sql    a read-only database view (DEPARTMENT_SOURCE_DATABASE_URL, DEPARTMENT_SOURCE_QUERY)
    off    nothing is read; departments are only managed by hand

The file, address and database options work exactly like the instructor
directory's (integrations/directory), and share its safety rules: https only,
size limit, a single SELECT that is rolled back.
"""

from __future__ import annotations

import csv
import io
import json
from urllib.parse import urlsplit

from django.conf import settings

from integrations.directory.file_source import fetch
from integrations.directory.sql_source import check_query, database_settings, read_records
from syllabrary import connection_settings as conf

from .base import DepartmentSource, DepartmentSourceError, MappingRow, check_columns, rows_from_records

PREFIX = "DEPARTMENT_SOURCE"
DEFAULT_QUERY = "SELECT * FROM syllabrary_department_map"


def _decode(data: bytes, what: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DepartmentSourceError(f"The department {what} is not UTF-8 text. Save or export it as UTF-8.") from exc


def parse_csv(data: bytes, where: str = "department file") -> list[MappingRow]:
    """CSV bytes (a nightly file, or one an administrator uploads) to checked rows."""
    reader = csv.DictReader(io.StringIO(_decode(data, "file"), newline=""))
    if not reader.fieldnames:
        raise DepartmentSourceError(f"The {where} is empty: it has no header row.")
    check_columns(list(reader.fieldnames), where)
    return rows_from_records(reader, where, first_row=2)


class FileSource(DepartmentSource):
    format = "csv"

    def __init__(self, location: str | None = None, auth_header: str | None = None, opener=None, **options):
        self.location = (location if location is not None else settings.DEPARTMENT_SOURCE_LOCATION).strip()
        self.auth_header = auth_header if auth_header is not None else settings.DEPARTMENT_SOURCE_AUTH_HEADER
        self.opener = opener
        if not self.location:
            raise DepartmentSourceError(
                "DEPARTMENT_SOURCE_LOCATION is empty. Set it to the file path or https:// address of the table."
            )

    def describe(self) -> str:
        parts = urlsplit(self.location)
        if parts.scheme in ("http", "https"):
            return f"{self.format.upper()} from {parts.scheme}://{parts.hostname}{parts.path}"
        return f"{self.format.upper()} file {self.location}"

    def read(self) -> list[MappingRow]:
        data = fetch(
            self.location, self.auth_header, self.opener, error=DepartmentSourceError, setting=PREFIX, what="department"
        )
        return self.parse(data)

    def parse(self, data: bytes) -> list[MappingRow]:
        return parse_csv(data)


class CSVSource(FileSource):
    name = "csv"
    label = "a CSV file"


class JSONSource(FileSource):
    name = "json"
    label = "JSON from a web address or file"
    format = "json"

    def __init__(self, *args, json_key: str | None = None, **options):
        super().__init__(*args, **options)
        self.json_key = (json_key if json_key is not None else conf.value("DEPARTMENT_SOURCE_JSON_KEY")).strip()

    def parse(self, data: bytes) -> list[MappingRow]:
        try:
            body = json.loads(_decode(data, "response"))
        except json.JSONDecodeError as exc:
            raise DepartmentSourceError(f"The department table is not valid JSON: {exc}") from exc
        for key in [k for k in self.json_key.split(".") if k]:
            if not isinstance(body, dict) or key not in body:
                raise DepartmentSourceError(
                    f"The JSON has no {key!r} key. Check DEPARTMENT_SOURCE_JSON_KEY ({self.json_key!r})."
                )
            body = body[key]
        if not isinstance(body, list) or not all(isinstance(r, dict) for r in body):
            raise DepartmentSourceError(
                "The JSON must be a list of objects, one per subject or course. If the list is inside an object, "
                "set DEPARTMENT_SOURCE_JSON_KEY to its key."
            )
        return rows_from_records(body, "department JSON")


class SQLSource(DepartmentSource):
    name = "sql"
    label = "a database view"

    def __init__(self, url: str | None = None, query: str | None = None, **options):
        self.url = (url if url is not None else settings.DEPARTMENT_SOURCE_DATABASE_URL).strip()
        self.query = (query if query is not None else settings.DEPARTMENT_SOURCE_QUERY).strip() or DEFAULT_QUERY
        if not self.url:
            raise DepartmentSourceError(
                "DEPARTMENT_SOURCE_DATABASE_URL is empty. Set it to the read-only database account IT gave you."
            )

    def describe(self) -> str:
        config = database_settings(self.url, f"{PREFIX}_DATABASE_URL", DepartmentSourceError)
        engine = config.get("ENGINE", "").rsplit(".", 1)[-1]
        return f"a {engine} database view ({config.get('HOST') or config.get('NAME', '')})"

    def read(self) -> list[MappingRow]:
        query = check_query(self.query, f"{PREFIX}_QUERY", DepartmentSourceError)
        columns, records = read_records(self.url, query, PREFIX, DepartmentSourceError, "department")
        if not records:
            check_columns(columns, "department view")
            return []
        return rows_from_records(records, "department view")


class SISSource(DepartmentSource):
    """The SIS adapter's course catalog (for Banner, the public class search's course catalog)."""

    name = "sis"
    label = "the course catalog in the student information system"

    def __init__(self, term: str | None = None, adapter=None, **options):
        self.term = term
        self._adapter = adapter

    @property
    def adapter(self):
        if self._adapter is None:
            from integrations.sis.registry import get_adapter

            self._adapter = get_adapter()
        return self._adapter

    def supported(self) -> bool:
        from integrations.sis.base import SISAdapter

        try:
            return type(self.adapter).list_departments is not SISAdapter.list_departments
        except Exception:
            return False

    @property
    def page_refresh(self) -> bool:
        # A live Banner catalog read pages through every course: minutes, too long for a web request.
        try:
            return not getattr(self.adapter, "slow_catalog", False)
        except Exception:
            return True

    def describe(self) -> str:
        name = getattr(settings, "SIS_ADAPTER", "") or "csv"
        return f"the course catalog from the SIS ({name})"

    def read(self) -> list[MappingRow]:
        from syllabrary.models import Term, term_order

        term = self.term
        if not term:
            latest = Term.objects.filter(sections__isnull=False).order_by(*term_order()).first()
            if latest is None:
                raise DepartmentSourceError("No term has sections yet. Sync the schedule first.")
            term = latest.code
        try:
            records = self.adapter.list_departments(term)
        except Exception as exc:  # the adapter's own errors (network, Banner busy)
            raise DepartmentSourceError(f"The SIS course catalog could not be read: {exc}") from exc
        return [
            MappingRow(
                subject=r.subject.strip().upper(), department=r.department[:200], college=(r.college or "")[:200]
            )
            for r in records
            if r.subject and r.department
        ]
