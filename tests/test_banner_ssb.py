"""Banner class search adapter, tested with made-up responses only (no network)."""

import io
import json
import urllib.parse
from datetime import date
from pathlib import Path

import pytest

from integrations.sis.banner_ssb import (
    BannerError,
    BannerSSBAdapter,
    _clock,
    format_credits,
    format_meetings,
    parse_section,
)
from integrations.sis.registry import get_adapter
from syllabrary.models import Section
from syllabrary.sync import sync

FIX = Path(__file__).resolve().parent / "fixtures" / "banner"
BASE = "https://banner.example.edu/StudentRegistrationSsb"


def load(name):
    return json.loads((FIX / name).read_text())


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeOpener:
    """Answers like Banner would, and records every request."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def open(self, req, timeout=None):
        url = urllib.parse.urlparse(req.full_url)
        params = dict(urllib.parse.parse_qsl(url.query))
        self.calls.append(
            (url.path.removeprefix("/StudentRegistrationSsb"), params, req.data, dict(req.header_items()))
        )
        body = self.routes[url.path.removeprefix("/StudentRegistrationSsb")](params, req.data)
        return FakeResponse(body.encode() if isinstance(body, str) else json.dumps(body).encode())


def search_route(params, data):
    return load("page1.json") if params["pageOffset"] == "0" else load("page2.json")


ROUTES = {
    "/ssb/classSearch/getTerms": lambda p, d: load("terms.json"),
    "/ssb/classSearch/resetDataForm": lambda p, d: "",
    "/ssb/term/search": lambda p, d: {"fwdURL": "x"},
    "/ssb/searchResults/searchResults": search_route,
    "/ssb/searchResults/getCourseDescription": lambda p, d: "<section>Survey of <b>early</b> history.</section>",
}


def adapter(**kw):
    sleeps = []
    a = BannerSSBAdapter(base_url=BASE, opener=FakeOpener(ROUTES), sleep=sleeps.append, **kw)
    return a, sleeps


def test_clock_and_credits():
    assert _clock("0930") == "9:30 AM"
    assert _clock("1300") == "1:00 PM"
    assert _clock("0000") == "12:00 AM"
    assert _clock(None) == ""
    assert format_credits({"creditHours": 3}) == "3"
    assert format_credits({"creditHourLow": 1, "creditHourHigh": 4}) == "1-4"
    assert format_credits({"creditHourLow": 1.5, "creditHourHigh": None}) == "1.5"
    assert format_credits({}) == ""


def test_format_meetings_merges_repeats_and_spans_dates():
    rows = load("page2.json")["data"][0]["meetingsFaculty"]
    assert format_meetings(rows) == (
        "MWF 1:00 PM-1:50 PM",
        "Example Arts Center 110",
        date(2027, 8, 16),
        date(2027, 12, 10),
    )


def test_parse_section_cleans_and_orders_primary_instructor_first():
    s = parse_section("202708", load("page1.json")["data"][0])
    assert (s.subject, s.course_number, s.section_number, s.crn) == ("HIST", "2111", "01", "40001")
    assert s.title == "United States History I & Survey"
    assert s.meeting_times == "TR 9:30 AM-10:45 AM"
    assert s.location == "Sample Hall 204"
    assert s.campus == "Main Campus" and s.modality == "Lecture" and s.credits == "3"
    assert [i.name for i in s.instructors] == ["Alex Example", "Riley Doe"]
    assert s.instructors[0].external_id == "alex.example@example.edu"


def test_person_key_ignores_session_bannerid():
    from integrations.sis.banner_ssb import person_key

    assert person_key({"displayName": "Doe, Riley", "bannerId": "12345"}) == "name:Riley Doe"
    assert person_key({"displayName": "Doe, Riley", "bannerId": "67890"}) == "name:Riley Doe"
    assert person_key({"displayName": "Doe, Riley", "emailAddress": "Riley.Doe@example.edu"}) == "riley.doe@example.edu"


def test_online_section_has_no_time_or_room():
    s = parse_section("202708", load("page1.json")["data"][1])
    assert s.meeting_times == "" and s.location == "Online" and s.instructors == ()
    assert s.start_date == date(2027, 8, 16)


def test_list_terms_strips_view_only():
    a, _ = adapter()
    assert [(t.code, t.name) for t in a.list_terms()] == [("202708", "Fall 2027"), ("202702", "Spring 2027")]


def test_list_sections_selects_term_pages_and_waits_between_requests():
    a, sleeps = adapter(delay=1.0)
    sections = a.list_sections("202708")
    assert [s.crn for s in sections] == ["40001", "40002", "40010"]
    paths = [c[0] for c in a.opener.calls]
    assert paths == [
        "/ssb/classSearch/resetDataForm",
        "/ssb/term/search",
        "/ssb/searchResults/searchResults",
        "/ssb/searchResults/searchResults",
    ]
    assert a.opener.calls[1][2] == b"term=202708"
    assert [c[1]["pageOffset"] for c in a.opener.calls[2:]] == ["0", "2"]
    assert all("Syllabrary" in c[3]["User-agent"] for c in a.opener.calls)
    assert len(sleeps) == 3 and all(0 < s <= 1.0 for s in sleeps)


def test_descriptions_are_optional_and_cached_per_course():
    a, _ = adapter(descriptions=True)
    sections = a.list_sections("202708")
    assert sections[0].description == "Survey of early history."
    asks = [c for c in a.opener.calls if c[0].endswith("getCourseDescription")]
    assert len(asks) == 2  # HIST 2111 once, MUSC 4900 once


def test_needs_a_url_and_reports_bad_responses(settings):
    settings.BANNER_SSB_URL = ""
    with pytest.raises(BannerError):
        BannerSSBAdapter()
    bad = BannerSSBAdapter(
        base_url=BASE, opener=FakeOpener({"/ssb/classSearch/getTerms": lambda p, d: "<html>"}), sleep=lambda s: None
    )
    with pytest.raises(BannerError):
        bad.list_terms()


def test_registry_builds_banner_adapter(settings):
    settings.BANNER_SSB_URL = BASE
    assert get_adapter("banner_ssb").name == "banner_ssb"


@pytest.mark.django_db
def test_sync_stores_new_fields():
    a, _ = adapter()
    a.list_terms = lambda: [t for t in BannerSSBAdapter.list_terms(a) if t.code == "202708"]
    result = sync(a)
    assert result.sections == 3
    s = Section.objects.get(crn="40010")
    assert (s.credits, s.location, s.campus, s.modality) == ("1-4", "Example Arts Center 110", "Main Campus", "Hybrid")
    assert (s.start_date, s.end_date) == (date(2027, 8, 16), date(2027, 12, 10))


def test_clean_description_strips_banner_markup():
    from integrations.sis.banner_ssb import clean_description

    raw = (
        '\r\n<section aria-labelledby="courseDescription">\r\n    <!--display course description-->\r\n'
        "    A study of the\r\n    organization&rsquo;s records.<br/>\r\n    <!--if there is a section description-->\r\n"
        "    Lab required.<br/>\r\n</section>"
    )
    assert clean_description(raw) == "A study of the organization’s records.\nLab required."
    assert clean_description("<section><!--none-->\r\n</section>") == ""
    assert clean_description("Course text.<br/>Section information text:<br/>This section is online.") == "Course text."
    assert clean_description("<section>No course description is available.</section>") == ""


CATALOG = [
    {"subject": "HIST", "department": "History Dept", "college": "College of Example Arts"},
    {"subject": "HIST", "department": "History Dept", "college": "College of Example Arts"},
    {"subject": "HIST", "department": "Honors Program", "college": "Honors College"},
    {"subject": "ENGL", "department": "English Dept", "college": "College of Example Arts"},
    {"subject": "MATH", "department": "Math Dept", "college": ""},
    {"subject": "XXXX", "department": None, "college": None},
]


def catalog_route(params, data):
    off, size = int(params["pageOffset"]), 4
    return {"success": True, "totalCount": len(CATALOG), "data": CATALOG[off : off + size]}


def catalog_adapter():
    routes = dict(ROUTES, **{"/ssb/courseSearchResults/courseSearchResults": catalog_route})
    return BannerSSBAdapter(base_url=BASE, opener=FakeOpener(routes), sleep=lambda s: None)


def test_list_departments_picks_the_main_department_per_subject():
    recs = {r.subject: r for r in catalog_adapter().list_departments("202702")}
    assert set(recs) == {"ENGL", "HIST", "MATH"}
    assert recs["HIST"].department == "History Dept"
    assert recs["HIST"].college == "College of Example Arts"
    assert recs["MATH"].college == ""


@pytest.mark.django_db
def test_sync_departments_only_adds(monkeypatch, django_user_model):
    from django.core.management import call_command

    from syllabrary.models import College, Department, Term

    Term.objects.create(code="202702", name="Spring 2027")
    chair = django_user_model.objects.create_user("chair")
    mine = Department.objects.create(name="Our English", subjects="ENGL")
    mine.chairs.add(chair)
    monkeypatch.setattr("integrations.sis.registry.get_adapter", lambda name=None: catalog_adapter())

    call_command("sync_departments", "--term", "202702", "--dry-run", stdout=io.StringIO())
    assert Department.objects.count() == 1

    out = io.StringIO()
    call_command("sync_departments", "--term", "202702", stdout=out)
    assert Department.objects.get(name="History Dept").subject_list() == ["HIST"]
    assert Department.objects.get(name="History Dept").college.name == "College of Example Arts"
    assert Department.objects.get(name="Math Dept").college is None
    assert Department.objects.get(name="Our English").subject_list() == ["ENGL"]
    assert list(mine.chairs.all()) == [chair]
    assert not Department.objects.filter(name="English Dept").exists()
    assert College.objects.count() == 1
    assert "1 rows differ from choices made on the Departments page" in out.getvalue()

    call_command("sync_departments", "--term", "202702", stdout=io.StringIO())
    assert Department.objects.count() == 3
