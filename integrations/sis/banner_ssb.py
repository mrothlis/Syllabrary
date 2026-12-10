"""Banner 9 Self-Service class search adapter (read-only, public schedule data).

Reads the same data a visitor sees in Banner's public "Browse Classes" page
(StudentRegistrationSsb): terms, sections, CRNs, titles, credits, meeting times,
rooms, campus, dates and instructor names. No login is used.

Important: these endpoints are not a documented Ellucian API. Before pointing
this adapter at an institution's Banner, get written approval from whoever
runs that Banner (campus IT, or the system office for hosted Banner). Keep the
polite defaults: one request at a time, a pause between requests, and a sync
no more than a few times a day.

Settings:
    BANNER_SSB_URL    e.g. https://banner.example.edu/StudentRegistrationSsb
    BANNER_SSB_DELAY  seconds to wait between requests (default 1.0)
    BANNER_SSB_DESCRIPTIONS  also fetch catalog descriptions, one request per
                      course (default false)
    BANNER_SSB_OUTCOMES  also fetch course learning outcomes ("Learning
                      Objectives" on the class search's Syllabus tab, kept in
                      Banner form SCASYLB), one request per course (default false)
    BANNER_SSB_RETRIES  how many times to try a request again after a dropped
                      connection, a timeout or a server error (default 4)
    BANNER_SSB_SNAPSHOT_DIR  folder of saved Banner data. When set, the sync
                      reads the copy that `download_banner` saved there instead
                      of asking Banner (see banner_snapshot.py)
"""

from __future__ import annotations

import dataclasses
import html
import http.client
import http.cookiejar
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime
from pathlib import Path

from django.conf import settings

from syllabrary import connection_settings as conf

from .base import DepartmentRecord, InstructorRecord, SectionRecord, SISAdapter, TermRecord, outcome_lines

USER_AGENT = "Syllabrary schedule import (open-source syllabus tool)"
PAGE_SIZE = 100
# Seconds to wait before each new try of a failed request (the last one repeats).
RETRY_WAITS = (5, 15, 30, 60)
PLACEHOLDER_ROOMS = {"N/A", "NA", "TBA", "TBD", "NONE"}
DAYS = [
    ("monday", "M"),
    ("tuesday", "T"),
    ("wednesday", "W"),
    ("thursday", "R"),
    ("friday", "F"),
    ("saturday", "S"),
    ("sunday", "U"),
]


class BannerError(RuntimeError):
    pass


def retryable(exc: BaseException) -> bool:
    """A failure worth trying again: a dropped connection, a timeout, or Banner busy (429, 5xx)."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 429 or exc.code >= 500
    return isinstance(exc, (urllib.error.URLError, OSError, http.client.HTTPException))


def term_name(description) -> str:
    return re.sub(r"\s*\(View Only\)\s*$", "", _clean(description))


def departments_from_rows(rows: Iterable[dict]) -> list[DepartmentRecord]:
    """Course catalog rows to one department (and college) per subject: the one
    that owns most of the subject's courses."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        subject = _clean(row.get("subject") or row.get("subjectCode")).upper()
        department = _clean(row.get("department"))
        if subject and department:
            counts[subject][(department, _clean(row.get("college")))] += 1
    return [
        DepartmentRecord(subject=subject, department=dept, college=college)
        for subject, c in sorted(counts.items())
        for (dept, college), _ in c.most_common(1)
    ]


def _clock(hhmm: str | None) -> str:
    """'0930' -> '9:30 AM'."""
    if not hhmm or len(hhmm) != 4 or not hhmm.isdigit():
        return ""
    h, m = int(hhmm[:2]), hhmm[2:]
    suffix = "AM" if h < 12 else "PM"
    return f"{(h % 12) or 12}:{m} {suffix}"


def _date(value: str | None) -> date | None:
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value or "", fmt).date()
        except ValueError:
            continue
    return None


def _clean(value) -> str:
    return html.unescape(str(value or "")).strip()


def listed_name(value) -> str:
    """Banner lists people as 'Last, First'; turn that into 'First Last', as is."""
    name = _clean(value)
    if name.count(",") == 1:
        last, first = (p.strip() for p in name.split(","))
        if last and first:
            return f"{first} {last}"
    return name


def display_name(value) -> str:
    """The name to show: 'First Last', with Banner's preferred first name.

    Banner writes a preferred first name in parentheses before the legal one,
    as in 'Fictional, (Drew)Andrew'. Show 'Drew Fictional'.
    """
    name = listed_name(value)
    return re.sub(r"^\(([^()]*\S[^()]*)\)\s*\S+", lambda m: m.group(1).strip(), name)


def clean_description(text: str) -> str:
    """Turn Banner's description HTML fragment into plain text ('' if none)."""
    text = re.sub(r"<!--.*?-->", " ", text or "", flags=re.S)
    text = re.sub(r"<br\s*/?>|</p>", "\x00", text, flags=re.I)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))
    text = "\n".join(p.strip() for p in text.split("\x00") if p.strip())
    # Banner appends notes for the one section asked about; keep only the course text.
    text = re.split(r"(?im)^section information( text)?:", text)[0].strip()
    if re.fullmatch(r"(?i)no (course )?(or section )?(description|information).*", text):
        return ""
    return text


def parse_syllabus_outcomes(text: str) -> str:
    """Learning objectives from Banner's Syllabus tab fragment, one per line ('' if none).

    The fragment has labelled parts ("Learning Objectives:", "Required
    Materials:", "Technical Requirements:"); only the first is used.
    """
    text = re.sub(r"<!--.*?-->", " ", text or "", flags=re.S)
    parts = re.split(r"<span[^>]*>\s*([^<:]{2,60}):\s*</span>", text)
    # parts = [before, label1, body1, label2, body2, ...]
    for label, body in zip(parts[1::2], parts[2::2], strict=False):
        if re.search(r"(?i)learning (objective|outcome)s?", label):
            body = re.sub(r"<br\s*/?>|</p>|</li>", "\n", body, flags=re.I)
            body = re.sub(r"<[^>]+>", " ", body)
            return outcome_lines(body)
    return ""


def person_key(faculty: dict) -> str:
    """A stable ID for an instructor.

    The public search's "bannerId" is not the person's Banner ID: it is a
    number made up per session, so it changes on every sync. Use the email
    when Banner shows one, otherwise the name.
    """
    email = _clean(faculty.get("emailAddress")).lower()
    # Keep the name as listed (preferred name included), so keys made by
    # earlier versions still match.
    return email or f"name:{listed_name(faculty.get('displayName'))}"


def format_meetings(meetings: list[dict]) -> tuple[str, str, date | None, date | None]:
    """Return (meeting text, location text, first start date, last end date)."""
    times, places, starts, ends = [], [], [], []
    for m in meetings or []:
        mt = m.get("meetingTime") or {}
        days = "".join(letter for key, letter in DAYS if mt.get(key))
        begin, end = _clock(mt.get("beginTime")), _clock(mt.get("endTime"))
        if days and begin:
            times.append(f"{days} {begin}-{end}")
        building, room = _clean(mt.get("buildingDescription")), _clean(mt.get("room"))
        if room.upper() in PLACEHOLDER_ROOMS:
            room = ""
        if building or room:
            places.append(" ".join(p for p in (building, room) if p))
        if d := _date(mt.get("startDate")):
            starts.append(d)
        if d := _date(mt.get("endDate")):
            ends.append(d)
    unique = lambda xs: list(dict.fromkeys(xs))  # noqa: E731 - keep order, drop repeats
    return (
        "; ".join(unique(times)),
        "; ".join(unique(places)),
        min(starts) if starts else None,
        max(ends) if ends else None,
    )


def format_credits(row: dict) -> str:
    low, high, fixed = row.get("creditHourLow"), row.get("creditHourHigh"), row.get("creditHours")
    num = lambda v: f"{float(v):g}"  # noqa: E731
    if fixed is not None:
        return num(fixed)
    if low is not None and high is not None and float(high) > float(low):
        return f"{num(low)}-{num(high)}"
    return num(low) if low is not None else ""


def parse_section(term_code: str, row: dict, description: str = "") -> SectionRecord:
    meeting_text, location, start, end = format_meetings(row.get("meetingsFaculty") or [])
    faculty = sorted(row.get("faculty") or [], key=lambda f: not f.get("primaryIndicator"))
    instructors = tuple(
        InstructorRecord(
            external_id=person_key(f),
            name=display_name(f.get("displayName")),
            email=_clean(f.get("emailAddress")),
        )
        for f in faculty
        if f.get("displayName")
    )
    return SectionRecord(
        term_code=term_code,
        crn=_clean(row.get("courseReferenceNumber")),
        subject=_clean(row.get("subject")).upper(),
        course_number=_clean(row.get("courseNumber")),
        section_number=_clean(row.get("sequenceNumber")),
        title=_clean(row.get("courseTitle")),
        description=description,
        meeting_times=meeting_text,
        # Many schools leave instructional method blank for in-person classes;
        # fall back to the schedule type ("Lecture", "Lab") so the field is not empty.
        modality=_clean(row.get("instructionalMethodDescription")) or _clean(row.get("scheduleTypeDescription")),
        instructors=instructors,
        credits=format_credits(row),
        location=location,
        campus=_clean(row.get("campusDescription")),
        start_date=start,
        end_date=end,
    )


class BannerSSBAdapter(SISAdapter):
    name = "banner_ssb"

    def __init__(
        self,
        base_url: str | None = None,
        delay: float | None = None,
        descriptions: bool | None = None,
        outcomes: bool | None = None,
        opener=None,
        sleep=time.sleep,
        retries: int | None = None,
        snapshot_dir: str | Path | None = None,
        progress: Callable[[str], None] | None = None,
        **options,
    ):
        super().__init__(**options)
        self.base_url = (base_url or getattr(settings, "BANNER_SSB_URL", "")).rstrip("/")
        if snapshot_dir is None:
            snapshot_dir = getattr(settings, "BANNER_SSB_SNAPSHOT_DIR", "")
        # Reading a saved copy needs no Banner address; downloading one does.
        if not self.base_url and not snapshot_dir:
            raise BannerError("Set BANNER_SSB_URL, e.g. https://banner.example.edu/StudentRegistrationSsb")
        if self.base_url and not self.base_url.lower().startswith(("https://", "http://")):
            raise BannerError("BANNER_SSB_URL must start with https://")
        self.delay = conf.value("BANNER_SSB_DELAY") if delay is None else delay
        self.descriptions = conf.value("BANNER_SSB_DESCRIPTIONS") if descriptions is None else descriptions
        self.outcomes = conf.value("BANNER_SSB_OUTCOMES") if outcomes is None else outcomes
        self.retries = getattr(settings, "BANNER_SSB_RETRIES", 4) if retries is None else retries
        self.opener = opener or urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.sleep = sleep
        self.progress = progress or (lambda message: None)
        self._last = 0.0
        self._description_cache: dict[tuple[str, str], str] = {}
        self._outcomes_cache: dict[tuple[str, str], str] = {}
        self._fetched = 0
        self.snapshot = None
        if snapshot_dir:
            from .banner_snapshot import BannerSnapshot

            self.snapshot = BannerSnapshot(snapshot_dir)
            # A saved copy holds exactly the terms that were downloaded: sync all of them.
            self.complete_export = True

    @property
    def slow_catalog(self) -> bool:
        """Reading the whole course catalog live takes minutes; from a saved copy it is quick."""
        return self.snapshot is None

    @property
    def fetches_descriptions(self) -> bool:
        return bool(self.descriptions) and self.snapshot is None

    # --- HTTP -------------------------------------------------------------

    def _request(self, path: str, params: dict | None = None, data: dict | None = None) -> str:
        if not self.base_url:
            raise BannerError("Set BANNER_SSB_URL, e.g. https://banner.example.edu/StudentRegistrationSsb")
        url = f"{self.base_url}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        attempt = 0
        while True:
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                self.sleep(wait)
            req = urllib.request.Request(  # noqa: S310 (scheme checked in __init__)
                url,
                data=body,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json, text/html;q=0.8",
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
            try:
                with self.opener.open(req, timeout=30) as resp:
                    return resp.read().decode("utf-8", "replace")
            except Exception as e:  # network errors, HTTP errors
                if attempt < self.retries and retryable(e):
                    pause = RETRY_WAITS[min(attempt, len(RETRY_WAITS) - 1)]
                    attempt += 1
                    self.progress(f"Banner did not answer {path} ({e}). Trying again in {pause} seconds.")
                    self.sleep(pause)
                    continue
                tries = f" after {attempt + 1} tries" if attempt else ""
                raise BannerError(f"Banner request failed for {path}{tries}: {e}") from e
            finally:
                self._last = time.monotonic()

    def _json(self, path: str, params: dict | None = None, data: dict | None = None):
        text = self._request(path, params, data)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise BannerError(f"Banner returned something other than JSON for {path}.") from e

    def search_pages(self, mode: str, path: str, term_code: str) -> Iterator[dict]:
        """Every page of a class search ("search") or course catalog search
        ("courseSearch") for a term, as Banner sends it."""
        # Banner keeps the chosen term in the session, so reset and select it first.
        if mode == "search":
            self._request("/ssb/classSearch/resetDataForm", data={})
        self._request("/ssb/term/search", params={"mode": mode}, data={"term": term_code})
        offset = 0
        while True:
            page = self._json(
                path,
                {
                    "txt_term": term_code,
                    "pageOffset": offset,
                    "pageMaxSize": PAGE_SIZE,
                    "sortColumn": "subjectDescription",
                    "sortDirection": "asc",
                },
            )
            if not page.get("success", True):
                what = "class search" if mode == "search" else "course catalog search"
                raise BannerError(f"Banner refused the {what}.")
            yield page
            rows = page.get("data") or []
            offset += len(rows)
            if not rows or offset >= int(page.get("totalCount") or 0):
                return

    def fetch_description(self, term_code: str, crn) -> str:
        """Banner's description fragment (HTML) for a course, asked through one of its sections."""
        return self._request(
            "/ssb/searchResults/getCourseDescription", data={"term": term_code, "courseReferenceNumber": crn}
        )

    def fetch_syllabus(self, term_code: str, crn) -> str:
        """Banner's Syllabus tab fragment (HTML), which holds the learning objectives."""
        return self._request("/ssb/searchResults/getSyllabus", data={"term": term_code, "courseReferenceNumber": crn})

    def fetch_terms(self) -> list[dict]:
        return self._json("/ssb/classSearch/getTerms", {"searchTerm": "", "offset": 1, "max": 100})

    # --- Adapter interface --------------------------------------------------

    def list_offered_terms(self) -> list[TermRecord]:
        """The terms Banner itself offers now (always asks Banner)."""
        return [TermRecord(code=_clean(r["code"]), name=term_name(r["description"])) for r in self.fetch_terms()]

    def list_terms(self) -> list[TermRecord]:
        if self.snapshot is not None:
            return self.snapshot.list_terms()
        return self.list_offered_terms()

    def list_sections(self, term_code: str) -> list[SectionRecord]:
        if self.snapshot is not None:
            return self.snapshot.list_sections(term_code)
        out: list[SectionRecord] = []
        for page in self.search_pages("search", "/ssb/searchResults/searchResults", term_code):
            for row in page.get("data") or []:
                record = parse_section(term_code, row, self._description(term_code, row))
                outcomes = self._outcomes(term_code, row)
                if outcomes:
                    record = dataclasses.replace(record, learning_outcomes=outcomes)
                out.append(record)
            self.progress(f"Read {len(out)} of {page.get('totalCount') or len(out)} sections.")
        return out

    def list_departments(self, term_code: str) -> list[DepartmentRecord]:
        """Read the course catalog search, which names each course's department
        and college. A subject goes to the department that owns most of its courses."""
        if self.snapshot is not None:
            return self.snapshot.list_departments(term_code)
        rows = (
            row
            for page in self.search_pages("courseSearch", "/ssb/courseSearchResults/courseSearchResults", term_code)
            for row in page.get("data") or []
        )
        return departments_from_rows(rows)

    def _counted(self, text: str) -> str:
        self._fetched += 1
        if self._fetched % 25 == 0:
            self.progress(f"Fetched {self._fetched} course descriptions and outcomes so far.")
        return text

    def _description(self, term_code: str, row: dict) -> str:
        if not self.descriptions:
            return ""
        key = (_clean(row.get("subject")).upper(), _clean(row.get("courseNumber")))
        if key not in self._description_cache and not self.wants_description(*key):
            self._description_cache[key] = ""
        if key not in self._description_cache:
            text = self._counted(self.fetch_description(term_code, row.get("courseReferenceNumber")))
            self._description_cache[key] = clean_description(text)
        return self._description_cache[key]

    def _outcomes(self, term_code: str, row: dict) -> str:
        if not self.outcomes:
            return ""
        key = (_clean(row.get("subject")).upper(), _clean(row.get("courseNumber")))
        if key not in self._outcomes_cache and not self.wants_outcomes(*key):
            self._outcomes_cache[key] = ""
        if key not in self._outcomes_cache:
            text = self._counted(self.fetch_syllabus(term_code, row.get("courseReferenceNumber")))
            self._outcomes_cache[key] = parse_syllabus_outcomes(text)
        return self._outcomes_cache[key]
