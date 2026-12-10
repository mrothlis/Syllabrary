"""Saved copies ("snapshots") of Banner 9 class search data.

Reading a whole term from Banner's public class search takes many minutes,
and one dropped connection used to throw all of it away. Instead,
`download_banner` saves Banner's answers as files, one term at a time, and the
sync reads those files. So:

- a download that fails part way is picked up where it stopped next time;
- a failed download leaves the last complete copy in place, and the sync
  keeps working from it;
- course descriptions and outcomes are copied from the last download while
  they are fresh (SIS_DESCRIPTION_REFRESH_DAYS), with at most
  SIS_DESCRIPTION_REFRESH_PER_RUN older ones fetched again per run, so later
  downloads take a minute or two.

Layout of BANNER_SSB_SNAPSHOT_DIR:

    terms.json                 Banner's list of terms
    202702/                    the last complete download of a term
        snapshot.json          when it finished, and what it holds
        sections/page-00000.json ...   class search pages, as Banner sent them
        catalog/page-00000.json ...    course catalog pages (departments)
        descriptions/HIST_2111.html    one file per course
        outcomes/HIST_2111.html
    202702.incoming/           a download in progress (or one that stopped)
    202702.previous/           the copy before the last one, kept for comparison

The files hold only what anyone can see in Banner's Browse Classes.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from syllabrary import connection_settings as conf

from .banner_ssb import (
    BannerError,
    BannerSSBAdapter,
    _clean,
    clean_description,
    departments_from_rows,
    parse_section,
    parse_syllabus_outcomes,
    term_name,
)
from .base import DepartmentRecord, SectionRecord, TermRecord

FORMAT = 1
KINDS = ("descriptions", "outcomes")


def _safe(part: str) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "-", part) or "-"


def course_file(subject: str, number: str) -> str:
    return f"{_safe(subject.upper())}_{_safe(number)}.html"


def _check_term(code: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", code or ""):
        raise BannerError(f"{code!r} is not a term code (like 202702).")
    return code


def _write(path: Path, text: str) -> None:
    """Write a file whole or not at all, so a stopped download never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _remove(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)


class BannerSnapshot:
    """Read the saved copy."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def term_dir(self, code: str) -> Path:
        return self.root / _check_term(code)

    def manifest(self, code: str) -> dict | None:
        path = self.term_dir(code) / "snapshot.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def saved_terms(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(
            (
                p.name
                for p in self.root.iterdir()
                if p.is_dir() and "." not in p.name and (p / "snapshot.json").exists()
            ),
            reverse=True,
        )

    def list_terms(self) -> list[TermRecord]:
        """The downloaded terms, named as Banner names them."""
        names = {}
        terms_file = self.root / "terms.json"
        if terms_file.exists():
            names = {_clean(r["code"]): term_name(r["description"]) for r in json.loads(terms_file.read_text("utf-8"))}
        return [TermRecord(code=code, name=names.get(code, code)) for code in self.saved_terms()]

    def _rows(self, code: str, kind: str) -> Iterator[dict]:
        for page in sorted((self.term_dir(code) / kind).glob("page-*.json")):
            yield from json.loads(page.read_text(encoding="utf-8")).get("data") or []

    def _course_text(self, code: str, kind: str, subject: str, number: str) -> str | None:
        path = self.term_dir(code) / kind / course_file(subject, number)
        return path.read_text(encoding="utf-8") if path.exists() else None

    def list_sections(self, code: str) -> list[SectionRecord]:
        if self.manifest(code) is None:
            raise BannerError(
                f"There is no saved Banner data for term {code} in {self.root}. "
                f"Download it first: python manage.py download_banner --term {code}"
            )
        out = []
        for row in self._rows(code, "sections"):
            subject, number = _clean(row.get("subject")).upper(), _clean(row.get("courseNumber"))
            description = self._course_text(code, "descriptions", subject, number)
            record = parse_section(code, row, clean_description(description) if description else "")
            outcomes = self._course_text(code, "outcomes", subject, number)
            if outcomes:
                lines = parse_syllabus_outcomes(outcomes)
                if lines:
                    record = _with_outcomes(record, lines)
            out.append(record)
        return out

    def list_departments(self, code: str) -> list[DepartmentRecord]:
        """Departments from the saved course catalog; empty when the catalog wasn't saved."""
        if self.manifest(code) is None:
            return []
        return departments_from_rows(self._rows(code, "catalog"))


def _with_outcomes(record: SectionRecord, lines: str) -> SectionRecord:
    from dataclasses import replace

    return replace(record, learning_outcomes=lines)


def terms_to_download(snapshot: BannerSnapshot, asked: list[str] | None = None) -> list[str]:
    """--term if given, else SIS_SYNC_TERMS, else the terms already saved (a refresh)."""
    return list(asked or conf.value("SIS_SYNC_TERMS") or snapshot.saved_terms())


@dataclass
class DownloadResult:
    term: str
    sections: int = 0
    courses: int = 0
    fetched: dict[str, int] = field(default_factory=lambda: dict.fromkeys(KINDS, 0))
    kept: dict[str, int] = field(default_factory=lambda: dict.fromkeys(KINDS, 0))
    resumed: dict[str, int] = field(default_factory=lambda: dict.fromkeys(KINDS, 0))
    catalog: bool = False
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        parts = [f"Saved term {self.term}: {self.sections} sections in {self.courses} courses."]
        for kind in KINDS:
            total = self.fetched[kind] + self.kept[kind] + self.resumed[kind]
            if total:
                parts.append(
                    f"{kind.capitalize()}: {self.fetched[kind]} fetched, {self.kept[kind]} kept from the last "
                    f"download, {self.resumed[kind]} from the stopped download."
                )
        parts.append("Departments saved." if self.catalog else "No department list (catalog search not available).")
        return " ".join(parts)


class BannerDownloader:
    """Save a term from Banner's class search into the snapshot folder."""

    def __init__(
        self,
        client: BannerSSBAdapter,
        root: str | Path,
        progress: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.time,
        refresh_days: int | None = None,
        refresh_per_run: int | None = None,
    ):
        self.client = client
        self.snapshot = BannerSnapshot(root)
        self.root = self.snapshot.root
        self.progress = progress or (lambda message: None)
        self.client.progress = self.progress
        self.clock = clock
        days = conf.value("SIS_DESCRIPTION_REFRESH_DAYS") if refresh_days is None else refresh_days
        self.max_age = days * 86400
        self.per_run = conf.value("SIS_DESCRIPTION_REFRESH_PER_RUN") if refresh_per_run is None else refresh_per_run

    def download_terms(self) -> list[dict]:
        rows = self.client.fetch_terms()
        _write(self.root / "terms.json", json.dumps(rows, indent=1))
        return rows

    def download_term(self, code: str, fresh: bool = False) -> DownloadResult:
        code = _check_term(code)
        result = DownloadResult(term=code)
        current = self.root / code
        incoming = self.root / f"{code}.incoming"
        if fresh:
            _remove(incoming)
        if incoming.exists():
            self.progress(f"Picking up the download of term {code} that stopped before.")
        incoming.mkdir(parents=True, exist_ok=True)

        # Sections: a few dozen requests, so always read fresh (never mixed with an older copy).
        sections_dir = incoming / "sections"
        _remove(sections_dir)
        courses: dict[tuple[str, str], str] = {}
        for i, page in enumerate(self.client.search_pages("search", "/ssb/searchResults/searchResults", code)):
            _write(sections_dir / f"page-{i:05d}.json", json.dumps(page))
            for row in page.get("data") or []:
                key = (_clean(row.get("subject")).upper(), _clean(row.get("courseNumber")))
                courses.setdefault(key, row.get("courseReferenceNumber"))
                result.sections += 1
            self.progress(
                f"Term {code}: read {result.sections} of {page.get('totalCount') or result.sections} sections."
            )
        sections_dir.mkdir(parents=True, exist_ok=True)
        result.courses = len(courses)

        for kind, wanted, fetch in (
            ("descriptions", self.client.descriptions, self.client.fetch_description),
            ("outcomes", self.client.outcomes, self.client.fetch_syllabus),
        ):
            if wanted:
                self._course_files(code, kind, fetch, courses, current, incoming, result)

        # The course catalog names each subject's department. Optional: some
        # Banners don't offer it, and Syllabrary works without departments.
        catalog_dir = incoming / "catalog"
        _remove(catalog_dir)
        try:
            for i, page in enumerate(
                self.client.search_pages("courseSearch", "/ssb/courseSearchResults/courseSearchResults", code)
            ):
                _write(catalog_dir / f"page-{i:05d}.json", json.dumps(page))
            result.catalog = True
        except BannerError as exc:
            _remove(catalog_dir)
            result.warnings.append(f"Term {code}: the course catalog (departments) was not saved: {exc}")

        manifest = {
            "format": FORMAT,
            "term": code,
            "source": self.client.base_url,
            "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sections": result.sections,
            "courses": result.courses,
            "descriptions": bool(self.client.descriptions),
            "outcomes": bool(self.client.outcomes),
            "catalog": result.catalog,
        }
        _write(incoming / "snapshot.json", json.dumps(manifest, indent=1))
        previous = self.root / f"{code}.previous"
        _remove(previous)
        if current.exists():
            os.replace(current, previous)
        os.replace(incoming, current)
        return result

    def download(self, codes: list[str], fresh: bool = False) -> tuple[list[DownloadResult], list[str]]:
        """Download each term; a term that fails keeps its last complete copy.

        Returns the finished downloads and a message for each term that failed.
        """
        results, failures = [], []
        try:
            self.download_terms()
        except BannerError as exc:
            failures.append(f"The list of terms was not updated: {exc}")
        for code in codes:
            try:
                results.append(self.download_term(code, fresh=fresh))
            except BannerError as exc:
                kept = "The last complete copy is still used. " if (self.root / code).exists() else ""
                failures.append(
                    f"Term {code} was not downloaded: {exc}. {kept}Run download_banner again to pick up where "
                    "it stopped."
                )
        return results, failures

    def _course_files(self, code, kind, fetch, courses, current, incoming, result) -> None:
        budget = self.per_run
        now = self.clock()
        total = len(courses)
        for done, ((subject, number), crn) in enumerate(courses.items(), start=1):
            name = course_file(subject, number)
            target = incoming / kind / name
            if target.exists():
                result.resumed[kind] += 1
            else:
                old = current / kind / name
                stale = old.exists() and now - old.stat().st_mtime > self.max_age
                if old.exists() and (not stale or budget <= 0):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(old, target)  # keeps the date it was fetched
                    result.kept[kind] += 1
                else:
                    if stale:
                        budget -= 1
                    _write(target, fetch(code, crn))
                    result.fetched[kind] += 1
            if done % 25 == 0 or done == total:
                self.progress(
                    f"Term {code}: {kind} {done} of {total} "
                    f"({result.fetched[kind]} fetched, {result.kept[kind]} kept, {result.resumed[kind]} resumed)."
                )
