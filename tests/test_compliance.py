import csv
import io

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary.compliance import _safe
from syllabrary.models import Department, Section, Syllabus, SyllabusTemplate
from syllabrary.sync import sync
from tests.test_sis import SAMPLE

URL = reverse("syllabrary:compliance")
CSV_URL = reverse("syllabrary:compliance_csv")
SPRING = "202702"  # sample sections: ENGL 1101 20001, 20002; MATH 1111 20010, 20011


@pytest.fixture
def data(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    User = get_user_model()
    admin = User.objects.create_user("admin", password="x", is_staff=True)
    owner = User.objects.create_user("alex", password="x")
    template = SyllabusTemplate.default()

    def syllabus(crns, status):
        secs = list(Section.objects.filter(term__code=SPRING, crn__in=crns))
        s = Syllabus.objects.create(
            course=secs[0].course, term=secs[0].term, template=template, owner=owner, status=status
        )
        s.sections.set(secs)
        return s

    syllabus(["20001", "20002"], Syllabus.Status.PUBLISHED)  # one syllabus, two sections
    syllabus(["20010"], Syllabus.Status.DRAFT)
    # 20011 has none.
    return {"admin": admin, "owner": owner}


def test_requires_staff_or_chair(client, data):
    assert client.get(URL).status_code == 302  # to sign in
    client.force_login(data["owner"])
    assert client.get(URL).status_code == 403
    assert client.get(CSV_URL).status_code == 403


def test_admin_sees_status_and_percentages(client, data):
    client.force_login(data["admin"])
    resp = client.get(URL, {"term": SPRING})
    report = resp.context
    assert report["overall"].total == 4
    assert report["overall"].counts == {"none": 1, "draft": 1, "submitted": 0, "published": 2}
    assert report["overall"].percent == 50
    by_subject = {g.name: g.percent for g in report["groups"]}
    assert by_subject == {"ENGL": 100, "MATH": 0}
    html = resp.content.decode()
    assert "50%" in html and "Not started" in html
    assert 'href="/manage/compliance/"' in html  # nav link


def test_cancelled_sections_are_excluded(client, data):
    Section.objects.filter(crn="20011").update(listed=False)
    client.force_login(data["admin"])
    overall = client.get(URL, {"term": SPRING}).context["overall"]
    assert overall.total == 3 and overall.counts["none"] == 0


def test_filters(client, data):
    client.force_login(data["admin"])
    rows = client.get(URL, {"term": SPRING, "subject": "math"}).context["rows"]
    assert [r.section.crn for r in rows] == ["20010", "20011"]
    rows = client.get(URL, {"term": SPRING, "status": "unpublished"}).context["rows"]
    assert {r.status for r in rows} == {"draft", "none"}
    rows = client.get(URL, {"term": SPRING, "instructor": "jordan"}).context["rows"]
    assert [r.section.crn for r in rows] == ["20011"]
    # A status filter narrows the list but not the totals.
    resp = client.get(URL, {"term": SPRING, "status": "none"})
    assert len(resp.context["rows"]) == 1 and resp.context["overall"].total == 4


def test_chair_sees_only_their_departments(client, data):
    chair = get_user_model().objects.create_user("chair", password="x")
    dept = Department.objects.create(name="Mathematics", subjects="math; stat")
    assert dept.subjects == "MATH, STAT"
    dept.chairs.add(chair)
    Department.objects.create(name="English", subjects="ENGL")
    client.force_login(chair)
    resp = client.get(URL, {"term": SPRING})
    assert resp.status_code == 200
    assert {r.section.course.subject for r in resp.context["rows"]} == {"MATH"}
    assert [d.name for d in resp.context["departments"]] == ["Mathematics"]
    assert 'href="/manage/compliance/"' in resp.content.decode()
    # Asking for another subject shows nothing rather than leaking it.
    assert client.get(URL, {"term": SPRING, "subject": "ENGL"}).context["rows"] == []


def test_admin_groups_by_department(client, data):
    Department.objects.create(name="English", subjects="ENGL")
    client.force_login(data["admin"])
    groups = client.get(URL, {"term": SPRING}).context["groups"]
    assert [(g.name, g.total) for g in groups] == [("English", 2), ("No department", 2)]


def test_csv_export(client, data):
    client.force_login(data["admin"])
    resp = client.get(CSV_URL, {"term": SPRING, "status": "unpublished"})
    assert resp["Content-Type"].startswith("text/csv")
    assert "syllabus-compliance-202702.csv" in resp["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))
    assert [(r["CRN"], r["Status"]) for r in rows] == [("20010", "Draft"), ("20011", "Not started")]
    assert rows[1]["Instructor emails"] == "jordan.demo@example.edu; sam.sample@example.edu"
    published = list(
        csv.DictReader(
            io.StringIO(client.get(CSV_URL, {"term": SPRING, "status": "published"}).content.decode("utf-8-sig"))
        )
    )
    assert published[0]["Public link"].endswith("/s/202702/20001/")


def test_csv_cells_cannot_be_formulas():
    assert _safe("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert _safe("ENGL") == "ENGL"
