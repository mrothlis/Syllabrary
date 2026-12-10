"""The department mapping: subjects and single courses, the official table, and the Departments page."""

import io
import json
import sqlite3

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse

from integrations.departments import registry
from integrations.departments.base import DepartmentSourceError, MappingRow, rows_from_records
from integrations.departments.sources import CSVSource, JSONSource, SQLSource, parse_csv
from syllabrary import access, compliance, departments, versions
from syllabrary.models import (
    AccessGrant,
    AuditEvent,
    College,
    CourseDepartment,
    Department,
    DepartmentRefresh,
    Section,
    SharedSection,
    Syllabus,
)
from tests.test_access import _fill_required, _user
from tests.test_rich_templates import _start, alex  # noqa: F401  (fixture)

User = get_user_model()


def _events(name):
    return list(AuditEvent.objects.filter(event=name).order_by("id"))


@pytest.fixture
def mapped(alex):  # noqa: F811
    """English (ENGL) in Letters, Mathematics (MATH) in Science, from the sample schedule."""
    letters = College.objects.create(name="College of Letters")
    science = College.objects.create(name="College of Science")
    english = Department.objects.create(name="English", subjects="ENGL", college=letters, sis_names="English Dept")
    math = Department.objects.create(name="Mathematics", subjects="MATH", college=science)
    return english, math


@pytest.fixture
def staff(client, db):
    user = User.objects.create_user("boss", password="pw-for-tests-only", is_staff=True)
    client.force_login(user)
    return client


# --- Looking up a course's department -----------------------------------------------------------


def test_a_single_course_can_belong_to_another_department(mapped):
    english, math = mapped
    CourseDepartment.objects.create(subject="engl", number="1101", department=math)
    dmap = departments.DepartmentMap()
    assert dmap.departments_for("ENGL", "1101") == [math]
    assert dmap.departments_for("ENGL", "2111") == [english]
    assert dmap.departments_for("ENGL") == [english]
    assert dmap.college_ids("ENGL", "1101") == {math.college_id}
    in_math = set(Section.objects.filter(dmap.q([math.pk])).values_list("course__subject", "course__number"))
    assert in_math == {("ENGL", "1101"), ("MATH", "1111")}
    assert not Section.objects.filter(dmap.q([english.pk])).exists()
    # A course moved to a retired department follows its subject.
    math.active = False
    math.save()
    assert departments.DepartmentMap().departments_for("ENGL", "1101") == [english]


def test_split_course():
    assert departments.split_course(" engl-3105 ") == ("ENGL", "3105")
    assert departments.split_course("MATH1111H") == ("MATH", "1111H")
    assert departments.split_course("nonsense here") == ("", "")


# --- Everything follows the mapping at once -------------------------------------------------------


def test_chairs_editors_and_shared_text_follow_a_moved_course(client, mapped):
    english, math = mapped
    chair, helper = _user("chair"), _user("helper")
    math.chairs.add(chair)
    AccessGrant.objects.create(user=helper, department=math)
    owner = User.objects.get(username="alex")
    s = _start(client, owner, ["20001"])
    _fill_required(s)
    SharedSection.objects.create(
        name="Math lab rules", department=math, section_key="additional_policies", text="<p>Math lab rules.</p>"
    )
    client.force_login(owner)
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.PUBLISHED and s.versions.count() == 1
    assert not access.can_edit(helper, s)
    versions.pending_refresh()()  # what runs after the commit: the Mathematics text isn't on ENGL 1101
    assert s.versions.count() == 1

    # The administrator moves ENGL 1101 to Mathematics.
    departments.move_course("ENGL", "1101", math)
    versions.pending_refresh()()
    s = Syllabus.objects.get(pk=s.pk)
    assert access.can_edit(helper, s)
    assert s.pk in set(access.editable_syllabi(helper).values_list("pk", flat=True))
    assert access.can_start(helper, Section.objects.get(crn="20002"))
    report = compliance.build_report(chair, {"term": "202702"})
    assert {r.section.crn for r in report["rows"]} >= {"20001", "20002", "20010", "20011"}
    assert all(r.departments == ["Mathematics"] for r in report["rows"])
    # The published syllabus got a new version with the Mathematics text.
    assert s.versions.count() == 2
    assert "Math lab rules" in json.dumps(s.versions.order_by("-number").first().blocks)

    # And back: the course follows its subject again.
    departments.reset_course("ENGL", "1101")
    assert not access.can_edit(helper, Syllabus.objects.get(pk=s.pk))
    rows_now = compliance.build_report(chair, {"term": "202702"})["rows"]
    assert {r.section.course.subject for r in rows_now} == {"MATH"}


def test_retired_departments_drop_out_of_chair_views_and_grants(mapped):
    english, math = mapped
    chair = _user("chair")
    english.chairs.add(chair)
    AccessGrant.objects.create(user=chair, department=english)
    assert compliance.can_view(chair)
    departments.move_subject("ENGL", math)
    departments.retire(english)
    assert not compliance.chaired_departments(chair).exists()
    assert access.area_departments(chair) == []


def test_scope_of_a_course_move(mapped):
    english, math = mapped
    o = CourseDepartment(subject="ENGL", number="1101", department=math)
    assert versions.scope_for(o).subjects == {"ENGL"}
    o.save()
    versions.remember_old(o)
    assert versions.scope_for(o) is None  # saved again unchanged


# --- Administrator changes ----------------------------------------------------------------------


def test_move_subject_takes_it_out_of_every_other_department(mapped):
    english, math = mapped
    Department.objects.filter(pk=math.pk).update(subjects="MATH, ENGL")  # typed twice in the admin
    left = departments.move_subject("engl", math)
    assert left == ["English"]
    english.refresh_from_db()
    math.refresh_from_db()
    assert english.subject_list() == [] and math.subject_list() == ["ENGL", "MATH"]
    assert _events("department.subject_moved")[-1].details["left"] == "English"


def test_rename_keeps_the_official_name_and_merge_moves_everything(mapped):
    english, math = mapped
    humanities = departments.add_department("Humanities", english.college)
    plain = Department.objects.create(name="Writing", subjects="WRIT")
    departments.update_department(plain, "Writing Program", None, "")
    plain.refresh_from_db()
    assert plain.official_names() == ["Writing"]
    assert _events("department.changed")[-1].details["renamed_from"] == "Writing"

    chair, helper = _user("chair"), _user("helper")
    english.chairs.add(chair)
    grant = AccessGrant.objects.create(user=helper, department=english)
    shared = SharedSection.objects.create(
        name="E", department=english, section_key="additional_policies", text="<p>x</p>"
    )
    CourseDepartment.objects.create(subject="MATH", number="1111", department=english)
    moved = departments.merge(english, humanities)
    assert moved == {"subjects": ["ENGL"], "courses": 1, "grants": 1, "shared": 1}
    english.refresh_from_db()
    humanities.refresh_from_db()
    assert not english.active and english.subject_list() == []
    assert humanities.subject_list() == ["ENGL"]
    assert set(humanities.official_names()) == {"English Dept", "English"}
    assert list(humanities.chairs.all()) == [chair]
    grant.refresh_from_db()
    shared.refresh_from_db()
    assert grant.department == humanities and shared.department == humanities
    assert departments.DepartmentMap().departments_for("MATH", "1111") == [humanities]
    assert _events("department.merged")[-1].details["merged"] == "English"
    with pytest.raises(departments.MappingError, match="retired"):
        departments.move_subject("ENGL", english)


def test_retire_needs_an_empty_department(mapped):
    english, _ = mapped
    with pytest.raises(departments.MappingError, match="still has subjects"):
        departments.retire(english)
    with pytest.raises(departments.MappingError, match="already a department"):
        departments.add_department(" english ")


# --- The official table -------------------------------------------------------------------------


def rows(*items):
    return [MappingRow(subject=s, course_number=n, department=d, college=c) for s, n, d, c in items]


def test_the_table_only_fills_gaps(mapped):
    english, math = mapped
    departments.move_subject("ENGL", math)  # an administrator's choice
    run = departments.refresh(
        rows=rows(
            ("ENGL", "", "English Dept", "College of Letters"),
            ("MATH", "", "Mathematics", ""),
            ("HIST", "", "History Dept", "College of Letters"),
            ("COMM", "", "English Dept", ""),
            ("MATH", "2008", "English Dept", ""),
            ("PHYS", "1111", "Physics Dept", "College of Science"),
        )
    )
    assert run.status == DepartmentRefresh.OK
    # PHYS is listed only by course, so the whole subject goes to Physics Dept.
    assert (run.subjects_added, run.courses_added, run.new_departments, run.new_colleges) == (3, 1, 2, 0)
    assert run.differs == 1  # ENGL: Mathematics here, English Dept in the table
    math.refresh_from_db()
    english.refresh_from_db()
    assert math.subject_list() == ["ENGL", "MATH"]  # not moved back
    assert english.subject_list() == ["COMM"]  # found by its official name, though it is called "English"
    assert Department.objects.get(name="History Dept").college.name == "College of Letters"
    dmap = departments.DepartmentMap()
    assert dmap.departments_for("MATH", "2008") == [english]
    assert dmap.departments_for("PHYS", "1111")[0].name == "Physics Dept"
    assert [d["label"] for d in departments.differences()] == ["ENGL"]
    assert _events("departments.refreshed")[-1].details["subjects_added"] == "3"

    # A second read changes nothing; an administrator's course choice is kept.
    departments.move_course("MATH", "2008", math)
    again = departments.refresh(rows=rows(("MATH", "", "Mathematics", ""), ("MATH", "2008", "English Dept", "")))
    assert (again.subjects_added, again.courses_added, again.differs) == (0, 0, 1)
    assert departments.DepartmentMap().departments_for("MATH", "2008") == [math]
    # Following the table instead.
    departments.move_course("MATH", "2008", english)
    assert departments.differences() == []


def test_retired_departments_get_nothing_new(mapped):
    english, math = mapped
    departments.move_subject("ENGL", math)
    departments.retire(english)
    departments.refresh(rows=rows(("WRIT", "", "English Dept", "")))
    english.refresh_from_db()
    assert english.subject_list() == []
    assert not Department.objects.filter(name="English Dept").exists()


def test_empty_table_is_a_warning(mapped):
    run = departments.refresh(rows=[])
    assert run.status == DepartmentRefresh.WARNING and "no rows" in run.warnings[0]


def test_unassigned_subjects_show_the_tables_suggestion(mapped):
    english, math = mapped
    departments.refresh(rows=rows(("MATH", "", "Mathematics", "")))
    math.subjects = ""
    math.save()
    waiting = departments.unassigned()
    assert [w["subject"] for w in waiting] == ["MATH"]
    assert waiting[0]["sections"] == 2 and waiting[0]["suggested_department"] == math
    status = departments.status()
    assert status["unassigned"] == 1 and status["unassigned_sections"] == 2


# --- Sources --------------------------------------------------------------------------------------


def test_rows_from_records_checks_every_row():
    got = rows_from_records([{"SUBJECT": "engl", "DEPARTMENT": "English", "COURSE_NUMBER": 1101.0}], "view")
    assert got == [MappingRow("ENGL", "English", "1101", "", source_row=1)]
    with pytest.raises(DepartmentSourceError, match="no department column"):
        rows_from_records([{"subject": "ENGL"}], "file")
    with pytest.raises(DepartmentSourceError, match="row 2: ENGL is also on row 1"):
        rows_from_records([{"subject": "ENGL", "department": "A"}, {"subject": "ENGL", "department": "B"}], "file")
    assert rows_from_records([{"subject": "ENGL", "department": ""}], "file") == []  # nothing to fill in


def test_a_table_of_courses_places_subjects_by_most_courses(mapped):
    table = rows(
        ("BIOL", "1107", "Biology", "Science"),
        ("BIOL", "1108", "Biology", "Science"),
        ("BIOL", "3900", "Chemistry", "Science"),
    )
    run = departments.refresh(rows=table)
    assert (run.subjects_added, run.courses_added, run.rows) == (1, 1, 4)
    dmap = departments.DepartmentMap()
    assert dmap.departments_for("BIOL", "1107")[0].name == "Biology"
    assert dmap.departments_for("BIOL", "3900")[0].name == "Chemistry"
    assert CourseDepartment.objects.count() == 1


@override_settings(DEPARTMENT_SOURCE_COLUMN_SUBJECT="SUBJ_CODE", DEPARTMENT_SOURCE_COLUMN_DEPARTMENT="DEPT_DESC")
def test_column_names_come_from_settings():
    assert parse_csv(b"subj_code,dept_desc\nENGL,English\n")[0].department == "English"


def test_csv_and_json_files(tmp_path):
    path = tmp_path / "departments.csv"
    path.write_text("subject,course_number,department,college\nENGL,,English,Letters\nENGL,3105,Media,\n")
    got = CSVSource(location=str(path)).read()
    assert [r.key for r in got] == [("ENGL", ""), ("ENGL", "3105")]
    jpath = tmp_path / "departments.json"
    jpath.write_text(json.dumps({"data": [{"subject": "MATH", "department": "Mathematics"}]}))
    assert JSONSource(location=str(jpath), json_key="data").read()[0].subject == "MATH"
    with pytest.raises(DepartmentSourceError, match="no department file"):
        CSVSource(location=str(tmp_path / "missing.csv")).read()
    with pytest.raises(DepartmentSourceError, match="DEPARTMENT_SOURCE_LOCATION must start with https"):
        CSVSource(location="http://example.edu/departments.csv").read()


@pytest.mark.django_db
def test_sql_view(tmp_path):
    path = tmp_path / "campus.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE stvsubj (CODE TEXT, DEPT TEXT, COLL TEXT)")
    con.execute(
        "CREATE VIEW syllabrary_department_map AS SELECT CODE AS subject, DEPT AS department, COLL AS college "
        "FROM stvsubj"
    )
    con.execute("INSERT INTO stvsubj VALUES ('ENGL', 'English', 'Letters')")
    con.commit()
    con.close()
    source = SQLSource(url=f"sqlite:///{path}", query="")
    assert source.read() == [MappingRow("ENGL", "English", "", "Letters", source_row=1)]
    with pytest.raises(DepartmentSourceError, match="DEPARTMENT_SOURCE_QUERY must be a SELECT"):
        SQLSource(url=f"sqlite:///{path}", query="DROP TABLE stvsubj").read()


def test_registry(settings):
    settings.DEPARTMENT_SOURCE = "off"
    assert not registry.configured()
    settings.DEPARTMENT_SOURCE = "sis"
    settings.SIS_ADAPTER = "csv"
    assert not registry.configured()  # the CSV schedule adapter can't name departments
    settings.DEPARTMENT_SOURCE = "nope"
    with pytest.raises(DepartmentSourceError, match="Unknown DEPARTMENT_SOURCE"):
        registry.get_source()


@pytest.mark.django_db
def test_sync_sis_reads_the_table_afterwards(alex, tmp_path, settings):  # noqa: F811
    from tests.test_rich_templates import SAMPLE

    path = tmp_path / "departments.csv"
    path.write_text("subject,department,college\nENGL,English,Letters\nMATH,Mathematics,Science\n")
    settings.SIS_ADAPTER = "csv"
    settings.SIS_CSV_DIR = str(SAMPLE)
    settings.DEPARTMENT_SOURCE = "csv"
    settings.DEPARTMENT_SOURCE_LOCATION = str(path)
    out = io.StringIO()
    call_command("sync_sis", "--no-departments", stdout=out)
    assert not Department.objects.exists()
    call_command("sync_sis", stdout=out)
    assert "Department table: read 2 rows" in out.getvalue()
    assert Department.objects.get(name="English").college.name == "Letters"
    call_command("sync_departments", "--dry-run", stdout=out)
    assert "Would add 0 subjects" in out.getvalue()
    settings.DEPARTMENT_SOURCE_LOCATION = str(tmp_path / "gone.csv")
    with pytest.raises(CommandError, match="no department file"):
        call_command("sync_departments", stdout=out, stderr=io.StringIO())
    assert DepartmentRefresh.objects.first().status == DepartmentRefresh.FAILED


# --- The Departments page -----------------------------------------------------------------------


def test_page_is_for_administrators_only(client, mapped):
    client.force_login(_user("someone"))
    assert client.get(reverse("syllabrary:departments")).status_code == 302
    english, _ = mapped
    assert client.get(reverse("syllabrary:department", args=[english.pk])).status_code == 302


def test_page_shows_and_changes_the_mapping(staff, mapped):
    english, math = mapped
    english.chairs.add(_user("riley", first_name="Riley", last_name="Doe"))
    page = staff.get(reverse("syllabrary:departments"))
    assert page.status_code == 200
    html = page.content.decode()
    assert "English" in html and "College of Letters" in html and "Riley Doe" in html
    assert "Every subject in the current schedule has a department" in html
    assert staff.get(reverse("syllabrary:department", args=[english.pk])).status_code == 200

    # Move MATH out, so it needs a department, then place it from the list.
    staff.post(
        reverse("syllabrary:department", args=[math.pk]),
        {"action": "move_subject", "subject": "MATH", "to": english.pk},
    )
    page = staff.get(reverse("syllabrary:departments"))
    assert [w["subject"] for w in page.context["waiting"]] == []
    english.refresh_from_db()
    assert english.subject_list() == ["ENGL", "MATH"]
    staff.post(reverse("syllabrary:departments"), {"action": "assign", "subject": "MATH", "department": math.pk})
    math.refresh_from_db()
    assert math.subject_list() == ["MATH"]

    # Single courses.
    staff.post(reverse("syllabrary:department", args=[math.pk]), {"action": "move_course", "course": "engl 1101"})
    override = CourseDepartment.objects.get()
    assert (override.subject, override.number, override.department, override.set_by) == ("ENGL", "1101", math, "boss")
    resp = staff.post(
        reverse("syllabrary:department", args=[math.pk]),
        {"action": "move_course", "course": "not a course"},
        follow=True,
    )
    assert "Enter a course as subject and number" in resp.content.decode()
    staff.post(reverse("syllabrary:department", args=[math.pk]), {"action": "reset_course", "override": override.pk})
    assert not CourseDepartment.objects.exists()

    # Add, rename, merge, retire, restore.
    resp = staff.post(
        reverse("syllabrary:departments"),
        {"action": "add", "name": "Writing", "subjects": "WRIT, COMM", "new_college": "College of Letters"},
    )
    writing = Department.objects.get(name="Writing")
    assert resp.url == reverse("syllabrary:department", args=[writing.pk])
    assert writing.subject_list() == ["COMM", "WRIT"] and writing.college == english.college
    staff.post(
        reverse("syllabrary:department", args=[writing.pk]),
        {"action": "edit", "name": "Writing Program", "college": "", "official_names": ""},
    )
    writing.refresh_from_db()
    assert writing.name == "Writing Program" and writing.college is None and writing.official_names() == ["Writing"]
    resp = staff.post(reverse("syllabrary:department", args=[writing.pk]), {"action": "retire"}, follow=True)
    assert "still has subjects" in resp.content.decode()
    staff.post(reverse("syllabrary:department", args=[writing.pk]), {"action": "merge", "into": english.pk})
    writing.refresh_from_db()
    assert not writing.active
    page = staff.get(reverse("syllabrary:departments")).content.decode()
    assert "Retired departments (1)" in page
    staff.post(reverse("syllabrary:department", args=[writing.pk]), {"action": "restore"})
    writing.refresh_from_db()
    assert writing.active
    staff.post(reverse("syllabrary:department", args=[writing.pk]), {"action": "retire"})
    writing.refresh_from_db()
    assert not writing.active

    for event in ("department.subject_moved", "department.course_moved", "department.course_reset", "department.added"):
        assert _events(event) and _events(event)[-1].username == "boss", event
    for event in ("department.changed", "department.merged", "department.retired", "department.restored"):
        assert _events(event), event


def test_upload_and_use_official(staff, mapped):
    english, math = mapped
    data = b"subject,course_number,department,college\nENGL,,Mathematics,\nHIST,,History,Letters\n"
    from django.core.files.uploadedfile import SimpleUploadedFile

    resp = staff.post(
        reverse("syllabrary:departments_upload"), {"file": SimpleUploadedFile("d.csv", data)}, follow=True
    )
    html = resp.content.decode()
    assert "added 1 subjects" in html and "1 rows differ" in html
    assert Department.objects.filter(name="History").exists()
    diffs = resp.context["differences"]
    assert [(d["label"], d["official"]) for d in diffs] == [("ENGL", "Mathematics")]
    staff.post(reverse("syllabrary:departments"), {"action": "use_official", "subject": "ENGL", "number": ""})
    math.refresh_from_db()
    assert "ENGL" in math.subject_list()
    bad = staff.post(
        reverse("syllabrary:departments_upload"), {"file": SimpleUploadedFile("d.csv", b"code,name\n")}, follow=True
    )
    assert "Nothing was changed" in bad.content.decode()
    assert DepartmentRefresh.objects.first().status == DepartmentRefresh.FAILED
    assert DepartmentRefresh.objects.first().username == "boss"


def test_refresh_button_without_a_table(staff, mapped, settings):
    settings.DEPARTMENT_SOURCE = "off"
    resp = staff.post(reverse("syllabrary:departments_refresh"), follow=True)
    assert "No department table is set up" in resp.content.decode()


def test_site_check_and_new_term_list_subjects_without_a_department(staff, mapped):
    from syllabrary import new_term, sitecheck

    assert sitecheck.departments().status == sitecheck.OK
    _, math = mapped
    math.subjects = ""
    math.save()
    check = sitecheck.departments()
    assert check.status == sitecheck.WARN and "1 subjects" in check.summary
    from syllabrary.models import Term

    step = {s.key: s for s in new_term.steps(Term.objects.get(code="202702"))}["departments"]
    assert not step.done and "MATH" in step.detail


def test_live_banner_catalog_is_not_read_from_the_page(admin_client, settings, monkeypatch):
    from integrations.departments import sources

    class SlowAdapter:
        slow_catalog = True

        def list_departments(self, term):  # pragma: no cover - must not be called
            raise AssertionError("read in a web request")

    monkeypatch.setattr(sources.SISSource, "supported", lambda self: True)
    monkeypatch.setattr(sources.SISSource, "adapter", property(lambda self: SlowAdapter()))
    settings.DEPARTMENT_SOURCE = "sis"
    from syllabrary import departments

    assert departments.status()["page_refresh"] is False
    page = admin_client.get(reverse("syllabrary:departments"))
    assert b"Read the table now" not in page.content
    response = admin_client.post(reverse("syllabrary:departments_refresh"), follow=True)
    assert b"takes several minutes" in response.content
