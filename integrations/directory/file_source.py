"""Read the instructor directory from a CSV or JSON file, on the server or at a web address.

INSTRUCTOR_DIRECTORY_SOURCE=csv (or json), and INSTRUCTOR_DIRECTORY_LOCATION
set to a file path (for example /data/directory/instructors.csv, which IT
replaces each night) or an https:// address. For an address that needs a
key, INSTRUCTOR_DIRECTORY_AUTH_HEADER is sent as the Authorization header
(for example "Bearer abc123").

JSON can be a list of objects, or an object with the list under
INSTRUCTOR_DIRECTORY_JSON_KEY (for example "data" or "results.people").
"""

from __future__ import annotations

import csv
import io
import json
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings

from syllabrary import connection_settings as conf

from .base import DirectoryError, DirectoryRow, DirectorySource, check_columns, rows_from_records

# A directory larger than this is almost certainly the wrong file.
MAX_BYTES = 50 * 1024 * 1024
TIMEOUT = 60
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def fetch(
    location: str,
    auth_header: str = "",
    opener=None,
    error: type[Exception] = DirectoryError,
    setting: str = "INSTRUCTOR_DIRECTORY",
    what: str = "directory",
) -> bytes:
    """The bytes at a file path or web address. Plain http is refused except to this computer.

    Also used for the department table (integrations/departments): ``error``,
    ``setting`` (the settings prefix) and ``what`` adjust the messages.
    """
    parts = urlsplit(location)
    if parts.scheme in ("http", "https"):
        if parts.scheme == "http" and (parts.hostname or "") not in LOCAL_HOSTS:
            raise error(
                f"{setting}_LOCATION must start with https:// (institutional data must not cross the network unencrypted)."
            )
        request = urllib.request.Request(location, headers={"Accept": "text/csv, application/json, */*"})  # noqa: S310
        if auth_header:
            request.add_header("Authorization", auth_header)
        open_url = (opener or urllib.request.build_opener()).open
        try:
            with open_url(request, timeout=TIMEOUT) as response:
                data = response.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as exc:
            hint = f" Check {setting}_AUTH_HEADER." if exc.code in (401, 403) else ""
            raise error(f"The {what} address answered {exc.code} {exc.reason}.{hint}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise error(f"Could not reach the {what} address: {getattr(exc, 'reason', exc)}") from exc
    else:
        path = Path(location)
        try:
            if path.stat().st_size > MAX_BYTES:
                raise error(f"{path} is larger than {MAX_BYTES // (1024 * 1024)} MB; is it the right file?")
            data = path.read_bytes()
        except FileNotFoundError as exc:
            raise error(
                f"There is no {what} file at {path}. Check {setting}_LOCATION, and that IT's "
                "nightly export is putting the file there."
            ) from exc
        except OSError as exc:
            raise error(f"Could not read the {what} file {path}: {exc}") from exc
    if len(data) > MAX_BYTES:
        raise error(f"The {what} is larger than {MAX_BYTES // (1024 * 1024)} MB; is it the right file?")
    return data


def _text(data: bytes, what: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DirectoryError(f"The directory {what} is not UTF-8 text. Ask IT to export it as UTF-8.") from exc


class FileSource(DirectorySource):
    format = "csv"

    def __init__(self, location: str | None = None, auth_header: str | None = None, opener=None, **options):
        self.location = (location if location is not None else settings.INSTRUCTOR_DIRECTORY_LOCATION).strip()
        self.auth_header = auth_header if auth_header is not None else settings.INSTRUCTOR_DIRECTORY_AUTH_HEADER
        self.opener = opener
        if not self.location:
            raise DirectoryError(
                "INSTRUCTOR_DIRECTORY_LOCATION is empty. Set it to the file path or https:// address of the directory."
            )

    def describe(self) -> str:
        parts = urlsplit(self.location)
        if parts.scheme in ("http", "https"):
            # Never show a user name, password or query (it may hold a key).
            return f"{self.format.upper()} from {parts.scheme}://{parts.hostname}{parts.path}"
        return f"{self.format.upper()} file {self.location}"

    def read(self) -> list[DirectoryRow]:
        return self.parse(fetch(self.location, self.auth_header, self.opener))

    def parse(self, data: bytes) -> list[DirectoryRow]:
        text = _text(data, "file")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames:
            raise DirectoryError("The directory file is empty: it has no header row.")
        check_columns(list(reader.fieldnames), "directory file")
        # Line 1 is the header, so the first person is on line 2.
        return rows_from_records(reader, "directory file", first_row=2)


class CSVSource(FileSource):
    name = "csv"
    label = "a CSV file"


class JSONSource(FileSource):
    name = "json"
    label = "JSON from a web address or file"
    format = "json"

    def __init__(self, *args, json_key: str | None = None, **options):
        super().__init__(*args, **options)
        self.json_key = (json_key if json_key is not None else conf.value("INSTRUCTOR_DIRECTORY_JSON_KEY")).strip()

    def parse(self, data: bytes) -> list[DirectoryRow]:
        try:
            body = json.loads(_text(data, "response"))
        except json.JSONDecodeError as exc:
            raise DirectoryError(f"The directory is not valid JSON: {exc}") from exc
        for key in [k for k in self.json_key.split(".") if k]:
            if not isinstance(body, dict) or key not in body:
                raise DirectoryError(
                    f"The JSON has no {key!r} key. Check INSTRUCTOR_DIRECTORY_JSON_KEY ({self.json_key!r})."
                )
            body = body[key]
        if not isinstance(body, list) or not all(isinstance(r, dict) for r in body):
            raise DirectoryError(
                "The JSON must be a list of objects, one per instructor. If the list is inside an object, set "
                "INSTRUCTOR_DIRECTORY_JSON_KEY to its key."
            )
        return rows_from_records(body, "directory JSON")
