"""Read the instructor directory from a read-only database view or query.

INSTRUCTOR_DIRECTORY_SOURCE=sql
INSTRUCTOR_DIRECTORY_DATABASE_URL   how to reach the database, in the same form as DATABASE_URL:
    oracle://user:password@host:1521/SERVICE_NAME     (Banner; pip install -r requirements-oracle.txt)
    mssql://user:password@host:1433/database          (pip install -r requirements-sqlserver.txt)
    postgres://user:password@host:5432/database
    mysql://user:password@host:3306/database          (pip install -r requirements-mysql.txt)
INSTRUCTOR_DIRECTORY_QUERY          the SELECT to run (default: every row of a view named
                                    syllabrary_instructor_directory)

The account should be able to read that one view and nothing else. Syllabrary
also refuses anything but a single SELECT, and rolls back after reading, so
it never changes the other database.
"""

from __future__ import annotations

import re

import dj_database_url
from django.conf import settings
from django.db.utils import ConnectionHandler

from .base import DirectoryError, DirectoryRow, DirectorySource, check_columns, rows_from_records

DEFAULT_QUERY = "SELECT * FROM syllabrary_instructor_directory"
BATCH = 1000


def check_query(
    query: str, setting: str = "INSTRUCTOR_DIRECTORY_QUERY", error: type[Exception] = DirectoryError
) -> str:
    """One SELECT (or WITH ... SELECT) statement, or ``error``."""
    text = query.strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", text):
        raise error(f"{setting} must be a SELECT statement (it only reads).")
    # A second statement after a semicolon (outside quotes) is refused.
    unquoted = re.sub(r"'(?:[^']|'')*'|\"[^\"]*\"", "''", text)
    if ";" in unquoted:
        raise error(f"{setting} must be a single SELECT statement, with no semicolons.")
    return text


ENGINE_NAMES = {
    "oracle": "an Oracle",
    "mssql": "a SQL Server",
    "postgresql": "a PostgreSQL",
    "mysql": "a MySQL",
    "sqlite3": "an SQLite",
}


def describe_view(config: dict) -> str:
    """'an Oracle database view (db.example.edu)' for the status pages; never the password."""
    engine = config.get("ENGINE", "").rsplit(".", 1)[-1]
    where = config.get("HOST") or config.get("NAME", "")
    if config.get("ENGINE") == "django.db.backends.oracle" and not config.get("HOST"):
        where = str(where).split(":", 1)[0]  # host:port/service -> host
    return f"{ENGINE_NAMES.get(engine, 'a ' + engine)} database view ({where})"


def database_settings(
    url: str, setting: str = "INSTRUCTOR_DIRECTORY_DATABASE_URL", error: type[Exception] = DirectoryError
) -> dict:
    """Django database settings for a URL, with the same SQL Server handling as DATABASE_URL."""
    try:
        config = dj_database_url.parse(url)
    except Exception as exc:  # unknown scheme and the like; never echo the URL (it holds a password)
        raise error(
            f"{setting} is not a database address Syllabrary understands. "
            "It looks like oracle://user:password@host:1521/SERVICE (see docs/instructor-directory.md)."
        ) from exc
    if url.lower().startswith(("mssql://", "mssqlms://")):
        config["ENGINE"] = "mssql"
        config.setdefault("OPTIONS", {}).setdefault("python_driver", "mssql_python")
    if config.get("ENGINE") == "django.db.backends.oracle" and config.get("HOST"):
        # Django treats NAME as an Oracle SID when HOST is set; institutional databases are
        # nearly always reached by service name, so use an Easy Connect string.
        config["NAME"] = f"{config['HOST']}:{config.get('PORT') or 1521}/{config.get('NAME') or ''}"
        config["HOST"] = config["PORT"] = ""
    config["CONN_MAX_AGE"] = 0
    return config


class SQLSource(DirectorySource):
    name = "sql"
    label = "a database view"

    def __init__(self, url: str | None = None, query: str | None = None, **options):
        self.url = (url if url is not None else settings.INSTRUCTOR_DIRECTORY_DATABASE_URL).strip()
        self.query = (query if query is not None else settings.INSTRUCTOR_DIRECTORY_QUERY).strip() or DEFAULT_QUERY
        if not self.url:
            raise DirectoryError(
                "INSTRUCTOR_DIRECTORY_DATABASE_URL is empty. Set it to the read-only database account IT gave you."
            )

    def describe(self) -> str:
        return describe_view(database_settings(self.url))

    def read(self) -> list[DirectoryRow]:
        columns, records = read_records(self.url, check_query(self.query))
        if not records:
            # Still check the columns, so a mistyped column name is reported even before IT fills the view.
            check_columns(columns, "directory view")
            return []
        return rows_from_records(records, "directory view")


def read_records(
    url: str,
    query: str,
    setting: str = "INSTRUCTOR_DIRECTORY",
    error: type[Exception] = DirectoryError,
    what: str = "directory",
) -> tuple[list[str], list[dict]]:
    """Run one checked SELECT on another database, read-only. Returns (column names, rows as dictionaries)."""
    handler = ConnectionHandler({"default": database_settings(url, f"{setting}_DATABASE_URL", error)})
    try:
        connection = handler["default"]
        try:
            connection.set_autocommit(False)
            with connection.cursor() as cursor:
                cursor.execute(query)
                columns = [c[0] for c in cursor.description or []]
                if not columns:
                    raise error(f"{setting}_QUERY returned no columns.")
                records = []
                while batch := cursor.fetchmany(BATCH):
                    records.extend(dict(zip(columns, row, strict=False)) for row in batch)
            connection.rollback()
        finally:
            connection.close()
    except error:
        raise
    except ImportError as exc:
        raise error(
            f"The database driver for {setting}_DATABASE_URL is not installed ({exc.name}). "
            "See docs/instructor-directory.md for the pip install line."
        ) from exc
    except Exception as exc:  # the driver's own error types differ per database
        raise error(f"The {what} database refused the query: {type(exc).__name__}: {exc}") from exc
    return columns, records
