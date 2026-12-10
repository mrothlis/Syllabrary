"""Schools without Banner or D2L: term order, section ID label, CSV columns and
templates, cross-listing, topics courses, the starter template, LMS settings,
the Word/PDF importer's patterns and code validation."""

import csv
import io
import json
import re
from datetime import date
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from integrations.lms.base import LaunchContext, PatternMappingRule, SectionKey, parse_section_param
from integrations.models import LTIPlatform, validate_pattern
from integrations.sis import columns
from integrations.sis.base import InstructorRecord, SectionRecord, SISAdapter, TermRecord
from integrations.sis.csv_adapter import CSVAdapter, instructor_records
from integrations.sis.registry import get_adapter
from syllabrary.compliance import default_term
from syllabrary.docimport.matching import Matcher
from syllabrary.forms import StartSyllabusForm
from syllabrary.importer import ImportError_, import_uploaded
from syllabrary.models import (
    Course,
    Instructor,
    Section,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
    Term,
    term_sort_key,
)
from syllabrary.sync import sync
from tests.test_sis import SAMPLE

ROOT = Path(__file__).resolve().parent.parent


class Upload(io.BytesIO):
    pass


def _csv(rows: list[dict], names: list[str]) -> Upload:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=names)
    w.writeheader()
    w.writerows(rows)
    return Upload(out.getvalue().encode())


def _write(tmp_path, terms: list[dict], sections: list[dict]) -> Path:
    for name, rows in (("terms.csv", terms), ("sections.csv", sections)):
        with open(tmp_path / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=columns.names(name))
            w.writeheader()
            w.writerows(rows)
    return tmp_path


TERMS = [
    {"code": "2027-SP", "name": "Spring 2027", "start_date": "2027-01-11", "end_date": "2027-05-07"},
    {"code": "2027-FA", "name": "Fall 2027", "start_date": "2027-08-16", "end_date": "2027-12-10"},
    {"code": "2027-SU", "name": "Summer 2027", "start_date": "2027-05-20", "end_date": "2027-08-01"},
]


def _section(term, crn, subject="HIST", number="1110", title="World History", **extra):
    row = {
        "term_code": term,
        "crn": crn,
        "subject": subject,
        "course_number": number,
        "section_number": "01",
        "title": title,
        "instructor_ids": "P1",
        "instructor_names": "Riley Example",
        "instructor_emails": "riley@example.edu",
    }
    row.update(extra)
    return row


# --- 1. Term order ------------------------------------------------------------------


@pytest.mark.django_db
def test_terms_are_ordered_by_start_date_not_code_text(tmp_path):
    sync(CSVAdapter(directory=_write(tmp_path, TERMS, [_section("2027-SP", "1"), _section("2027-FA", "2")])))
    # As text "2027-SP" > "2027-SU" > "2027-FA"; by date, fall is newest.
    assert list(Term.objects.values_list("code", flat=True)) == ["2027-FA", "2027-SU", "2027-SP"]
    Term.objects.create(code="ZZZ-NODATE", name="No dates")
    assert Term.objects.last().code == "ZZZ-NODATE"  # terms without a start date go last
    assert [t.code for t in sorted(Term.objects.all(), key=term_sort_key, reverse=True)][:3] == [
        "2027-FA",
        "2027-SU",
        "2027-SP",
    ]
    assert default_term([t for t in Term.objects.all() if t.end_date]).code in {"2027-SP", "2027-SU", "2027-FA"}
    newest = max(Term.objects.filter(start_date__isnull=False), key=term_sort_key)
    assert newest.code == "2027-FA"


@pytest.mark.django_db
def test_my_syllabi_and_public_pages_list_newest_term_first(client, tmp_path):
    sync(CSVAdapter(directory=_write(tmp_path, TERMS, [_section("2027-SP", "11"), _section("2027-FA", "12")])))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("riley", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="P1").update(user=user)
    client.force_login(user)
    for crn in ("11", "12"):
        client.post(reverse("syllabrary:start"), {"sections": [Section.objects.get(crn=crn).pk]})
    page = client.get(reverse("syllabrary:my_syllabi"))
    assert [s.term.code for s in page.context["syllabi"]] == ["2027-FA", "2027-SP"]
    assert [s.term.code for s in Syllabus.objects.all()] == ["2027-FA", "2027-SP"]


# --- 2. Section ID label ---------------------------------------------------------------


@pytest.fixture
def sample(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")


@pytest.mark.django_db
def test_section_id_label_replaces_crn_everywhere(client, sample, django_user_model):
    site = SiteSettings.load()
    site.section_id_label = "Class Nbr"
    site.section_id_help = "The 5-digit number in the class schedule."
    site.save()
    section = Section.objects.get(crn="20001")
    assert "Class Nbr 20001" in str(section) and "CRN" not in str(section)

    browse = client.get(reverse("syllabrary:browse")).content.decode()
    assert "Course, Class Nbr or instructor" in browse and "5-digit number" in browse
    not_posted = client.get(reverse("syllabrary:section_link", args=["202702", "20001"])).content.decode()
    assert "Class Nbr 20001" in not_posted and "CRN" not in not_posted

    staff = django_user_model.objects.create_user("staff", password="pw-for-tests-only", is_staff=True)
    client.force_login(staff)
    report = client.get(reverse("syllabrary:compliance"), {"term": "202702"}).content.decode()
    assert '<th scope="col">Class Nbr</th>' in report
    export = client.get(reverse("syllabrary:compliance_csv"), {"term": "202702"}).content.decode()
    assert "Class Nbr" in export.splitlines()[0]
    assert "Class Nbr" in client.get(reverse("syllabrary:import_schedule")).content.decode()


@pytest.mark.django_db
def test_detail_and_start_form_use_the_label(client, sample):
    site = SiteSettings.load()
    site.section_id_label = "Section ID"
    site.save()
    alex = get_user_model().objects.create_user("alex", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="900000001").update(user=alex)
    client.force_login(alex)
    page = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "(Section ID 20001)" in page and "CRN" not in page
    client.post(reverse("syllabrary:start"), {"sections": [Section.objects.get(crn="20001").pk]})
    s = Syllabus.objects.get()
    detail = client.get(s.get_absolute_url()).content.decode()
    assert "Section ID 20001" in detail and "CRN 20001" not in detail


# --- 3. CSV adapter ------------------------------------------------------------------


def test_instructors_without_ids_are_kept_with_a_warning():
    found, warnings = instructor_records(";P9;", "Ann Lee;Bo Chen;Cy Diaz", "ann@example.edu;;", "row 2")
    assert [(i.external_id, i.name) for i in found] == [
        ("ann@example.edu", "Ann Lee"),
        ("P9", "Bo Chen"),
        ("name-cy-diaz", "Cy Diaz"),
    ]
    assert len(warnings) == 2 and "row 2" in warnings[0] and "instructor_ids" in warnings[0]
    assert instructor_records("", "", "", "x") == ([], [])


@pytest.mark.django_db
def test_csv_sync_keeps_instructor_with_blank_id(tmp_path, caplog):
    row = _section("2027-SP", "1", instructor_ids="", instructor_names="Ann Lee", instructor_emails="Ann@Example.edu")
    adapter = CSVAdapter(directory=_write(tmp_path, TERMS[:1], [row]))
    sync(adapter)
    inst = Instructor.objects.get()
    assert inst.external_id == "ann@example.edu" and inst.name == "Ann Lee"
    assert adapter.warnings and "ann@example.edu" in caplog.text


def test_column_lists_are_the_single_source():
    from syllabrary.forms import ScheduleImportForm
    from syllabrary.importer import REQUIRED

    assert REQUIRED["sections.csv"] == {"term_code", "crn", "subject", "course_number", "section_number", "title"}
    assert "learning_outcomes" in columns.names("sections.csv")
    assert "learning_outcomes" in ScheduleImportForm().fields["sections"].help_text
    import integrations.sis.csv_adapter as module

    assert "crosslist_group" in module.__doc__ and "learning_outcomes" in module.__doc__
    docs = (ROOT / "docs" / "sis-adapters.md").read_text()
    for filename in columns.FILES:
        for name in columns.names(filename):
            assert f"`{name}`" in docs, f"{filename} column {name} missing from docs/sis-adapters.md"


def test_column_lengths_match_the_database():
    fields = {
        ("terms.csv", "code"): Term._meta.get_field("code"),
        ("terms.csv", "name"): Term._meta.get_field("name"),
        ("sections.csv", "crn"): Section._meta.get_field("crn"),
        ("sections.csv", "title"): Section._meta.get_field("title"),
        ("sections.csv", "subject"): Course._meta.get_field("subject"),
        ("sections.csv", "course_number"): Course._meta.get_field("number"),
        ("sections.csv", "crosslist_group"): Section._meta.get_field("crosslist_group"),
        ("sections.csv", "meeting_times"): Section._meta.get_field("meeting_times"),
        ("sections.csv", "instructor_ids"): Instructor._meta.get_field("external_id"),
    }
    by_name = {(f, c.name): c for f, cols in columns.FILES.items() for c in cols}
    for key, field in fields.items():
        assert by_name[key].max_length == field.max_length, key


# --- 4. Downloadable templates ------------------------------------------------------------


@pytest.mark.django_db
def test_csv_templates_download_for_staff_only(client, django_user_model, tmp_path):
    url = reverse("syllabrary:import_template", args=["sections.csv"])
    assert client.get(url).status_code == 302  # to the login page
    client.force_login(django_user_model.objects.create_user("staff", password="pw-for-tests-only", is_staff=True))
    resp = client.get(url)
    assert resp.status_code == 200 and resp["Content-Disposition"] == 'attachment; filename="sections.csv"'
    rows = list(csv.DictReader(io.StringIO(resp.content.decode())))
    assert len(rows) == 2 and list(rows[0]) == columns.names("sections.csv")
    terms = client.get(reverse("syllabrary:import_template", args=["terms.csv"])).content
    assert client.get(reverse("syllabrary:import_template", args=["other.csv"])).status_code == 404
    page = client.get(reverse("syllabrary:import_schedule")).content.decode()
    assert url in page and "YYYY-MM-DD" in page and "crosslist_group" in page
    # The templates import as they are.
    result = import_uploaded(Upload(terms), Upload(resp.content))
    assert result.terms == 2 and result.sections == 2


# --- 13. Allowed characters -------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "terms,sections,message",
    [
        ([{"code": "2027 SP", "name": "Spring"}], [], "terms.csv row 2: code '2027 SP' may only contain"),
        (TERMS[:1], [_section("2027-SP", "40/1")], "sections.csv row 2: crn '40/1' may only contain"),
        ([{"code": "2027SP", "name": "Spring", "start_date": "01/11/2027"}], [], "YYYY-MM-DD"),
    ],
)
def test_bad_codes_and_dates_give_a_row_error(terms, sections, message):
    t = _csv(terms, columns.names("terms.csv"))
    s = _csv(sections or [_section(terms[0]["code"].replace(" ", ""), "1")], columns.names("sections.csv"))
    with pytest.raises(ImportError_, match=re.escape(message)):
        import_uploaded(t, s)


def test_section_param_parsing_is_robust():
    assert parse_section_param("2027-SP:40123, 2027.FA:A-1 ,bad,:x,y:,2027-SP:40123") == [
        SectionKey("2027-SP", "40123"),
        SectionKey("2027.FA", "A-1"),
    ]
    assert parse_section_param("old:term:40123") == [SectionKey("old:term", "40123")]
    assert parse_section_param("") == []


# --- 5. Ethos ---------------------------------------------------------------------------


def test_choosing_ethos_explains_it_is_planned():
    with pytest.raises(LookupError, match="planned, not usable yet"):
        get_adapter("ethos")


# --- 6. Cross-listed courses --------------------------------------------------------------


@pytest.fixture
def crosslisted(db, tmp_path):
    rows = [
        _section("2027-SP", "101", "HIST", "3300", "Art and Empire", crosslist_group="XL1"),
        _section("2027-SP", "102", "ARTH", "3300", "Art and Empire", crosslist_group="XL1"),
        _section("2027-SP", "103", "ENGL", "1101", "Composition"),
    ]
    sync(CSVAdapter(directory=_write(tmp_path, TERMS[:1], rows)))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("riley", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="P1").update(user=user)
    return user


def test_one_syllabus_can_cover_cross_listed_courses(client, crosslisted):
    client.force_login(crosslisted)
    ids = [Section.objects.get(crn=c).pk for c in ("101", "102")]
    client.post(reverse("syllabrary:start"), {"sections": ids})
    s = Syllabus.objects.get()
    courses = [c.subject for c in s.courses()]
    assert s.sections.count() == 2 and sorted(courses) == ["ARTH", "HIST"] and courses[0] == s.course.subject
    s.publish()
    page = client.get(s.get_absolute_url()).content.decode()
    assert f"{courses[0]} 3300 / {courses[1]} 3300" in page
    assert f"Cross-listed as {courses[0]} 3300 and {courses[1]} 3300" in page
    found = client.get(reverse("syllabrary:browse"), {"q": "ARTH 3300"}).context["page"].object_list
    assert list(found) == [s]
    assert list(client.get(reverse("syllabrary:browse"), {"subject": "ARTH"}).context["page"].object_list) == [s]


def test_sections_of_different_courses_need_a_shared_group(crosslisted):
    qs = Section.objects.all()
    form = StartSyllabusForm({"sections": [Section.objects.get(crn=c).pk for c in ("101", "103")]}, queryset=qs)
    assert not form.is_valid() and "cross-listed" in str(form.errors)


# --- 7. Topics courses ---------------------------------------------------------------------


class _Topics(SISAdapter):
    name = "topics"

    def __init__(self, sections):
        super().__init__()
        self.sections = sections

    def list_terms(self):
        return [TermRecord("2027SP", "Spring 2027", date(2027, 1, 11))]

    def list_sections(self, term_code):
        return self.sections


def _rec(crn, title, course_title=""):
    return SectionRecord(
        "2027SP", crn, "ENGL", "2900", crn, title, course_title=course_title, instructors=(InstructorRecord("P", "P"),)
    )


@pytest.mark.django_db
def test_topics_course_keeps_its_catalog_title():
    Course.objects.create(subject="ENGL", number="2900", title="Topics in Literature")
    sync(_Topics([_rec("1", "Topics: Science Fiction"), _rec("2", "Topics: Gothic Novels")]))
    assert Course.objects.get().title == "Topics in Literature"
    assert Section.objects.get(crn="2").title == "Topics: Gothic Novels"
    assert Section.objects.get(crn="2").own_title == "Topics: Gothic Novels"
    # An explicit course_title wins; a section title equal to it is not repeated.
    sync(_Topics([_rec("1", "Literature Topics", "Literature Topics"), _rec("2", "Gothic", "Literature Topics")]))
    assert Course.objects.get().title == "Literature Topics"
    assert Section.objects.get(crn="1").own_title == ""
    assert Section.objects.get(crn="1").sis_changed is None  # a title change alone isn't a schedule change


@pytest.mark.django_db
def test_section_title_shows_on_the_syllabus(client):
    sync(_Topics([_rec("1", "Topics: Science Fiction", "Topics in Literature")]))
    call_command("load_starter_template")
    owner = get_user_model().objects.create_user("o", password="pw-for-tests-only")
    section = Section.objects.get()
    s = Syllabus.objects.create(
        course=section.course, term=section.term, template=SyllabusTemplate.default(), owner=owner
    )
    s.sections.set([section])
    s.publish()
    page = client.get(s.get_absolute_url()).content.decode()
    assert "<h1>Topics in Literature</h1>" in page and "Topics: Science Fiction" in page


# --- 8. Starter template ---------------------------------------------------------------------


@pytest.mark.django_db
def test_starter_template_is_neutral_and_becomes_default():
    call_command("load_starter_template")
    t = SyllabusTemplate.default()
    assert t.name == "Starter syllabus template"
    sections = {s.key: s for s in t.sections.all()}
    assert {"instructor_info", "schedule", "ai_use", "title_ix", "student_support", "syllabus_changes"} <= set(sections)
    assert {k for k, s in sections.items() if s.required} == {"instructor_info", "schedule"}
    text = " ".join(f"{s.title} {s.help_text}" for s in sections.values())
    assert not re.search(r"Georgia|USG|IMPACTS|Regents", text)
    call_command("load_starter_template")  # refreshing is safe
    assert SyllabusTemplate.objects.count() == 1 and t.sections.count() == len(sections)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "value,expected", [("", "Starter syllabus template"), ("generic", "Starter syllabus template"), ("usg", "USG")]
)
def test_setup_site_starter_template_choice(monkeypatch, value, expected):
    monkeypatch.delenv("DJANGO_SUPERUSER_USERNAME", raising=False)
    if value:
        monkeypatch.setenv("SYLLABRARY_STARTER_TEMPLATE", value)
    else:
        monkeypatch.delenv("SYLLABRARY_STARTER_TEMPLATE", raising=False)
    call_command("setup_site")
    assert SyllabusTemplate.objects.get().name.startswith(expected)


@pytest.mark.django_db
def test_setup_site_warns_on_unknown_starter_choice(monkeypatch):
    monkeypatch.delenv("DJANGO_SUPERUSER_USERNAME", raising=False)
    monkeypatch.setenv("SYLLABRARY_STARTER_TEMPLATE", "fancy")
    err = io.StringIO()
    call_command("setup_site", stderr=err)
    assert "not recognised" in err.getvalue() and not SyllabusTemplate.objects.exists()


# --- 9. Canvas configuration and course mapping -------------------------------------------------


@pytest.mark.django_db
def test_canvas_json_config(client):
    resp = client.get(reverse("lti:canvas_config"))
    assert resp.status_code == 200
    data = json.loads(resp.content)
    assert data["target_link_uri"].endswith(reverse("lti:launch"))
    assert data["oidc_initiation_url"].endswith(reverse("lti:login"))
    assert data["public_jwk_url"].endswith(reverse("lti:jwks"))
    ext = data["extensions"][0]
    assert ext["privacy_level"] == "public" and ext["platform"] == "canvas.instructure.com"
    placements = {p["placement"]: p for p in ext["settings"]["placements"]}
    assert placements["link_selection"]["message_type"] == "LtiDeepLinkingRequest"
    assert data["custom_fields"]["term"] == "$Canvas.term.name"


def _ctx(**kw):
    return LaunchContext(issuer="https://lms.example.edu", deployment_id="d", context_id="c", **kw)


def test_mapping_can_take_the_term_from_another_value_or_a_fixed_term():
    ctx = _ctx(custom={"section_sis_ids": "SEC-40123, SEC-40124", "term": "Spring 2027"})
    lookup = {"Spring 2027": "2027SP"}.get
    rule = PatternMappingRule(
        "custom:section_sis_ids", r"SEC-(?P<crn>\d+)", term_source="custom:term", term_lookup=lookup
    )
    assert rule.sections_for(ctx) == [SectionKey("2027SP", "40123"), SectionKey("2027SP", "40124")]
    fixed = PatternMappingRule("custom:section_sis_ids", r"SEC-(?P<crn>\d+)", fixed_term="2027FA")
    assert fixed.sections_for(ctx)[0] == SectionKey("2027FA", "40123")
    # No term anywhere: nothing matches, so the instructor picks.
    assert PatternMappingRule("custom:section_sis_ids", r"SEC-(?P<crn>\d+)").sections_for(ctx) == []


@pytest.mark.django_db
def test_platform_mapping_looks_up_term_names(crosslisted):
    platform = LTIPlatform(
        name="Canvas",
        issuer="https://canvas.example.edu",
        client_id="1",
        auth_login_url="https://canvas.example.edu/auth",
        key_set_url="https://canvas.example.edu/jwks",
        mapping_source="custom:course_sis_id",
        mapping_pattern=r"(?P<crn>\d+)$",
        mapping_term_source="custom:term",
    )
    platform.full_clean()
    keys = platform.mapping_rule().sections_for(_ctx(custom={"course_sis_id": "HIST-101", "term": "spring 2027"}))
    assert keys == [SectionKey("2027-SP", "101")]
    platform.mapping_term_source = ""
    with pytest.raises(Exception, match="term value or a fixed term"):
        platform.full_clean()
    with pytest.raises(Exception, match="crn"):
        validate_pattern(r"(?P<term>\d+)")


# --- 10. LMS how-to --------------------------------------------------------------------------


@pytest.mark.django_db
def test_lms_howto_shows_only_the_campus_lms(client, sample):
    alex = get_user_model().objects.create_user("alex", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="900000001").update(user=alex)
    client.force_login(alex)
    client.post(reverse("syllabrary:start"), {"sections": [Section.objects.get(crn="20001").pk]})
    page = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    for lms in ("d2l", "canvas", "moodle", "blackboard", "other"):
        assert f'id="lms-steps-{lms}"' in page
    site = SiteSettings.load()
    site.lms_name = "canvas"
    site.save()
    page = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert 'id="lms-steps-canvas" open' in page and "External URL" in page
    assert "lms-steps-d2l" not in page and "lms-steps-moodle" not in page and "onclick" not in page


# --- 11. Word/PDF importer patterns ----------------------------------------------------------------


@pytest.mark.django_db
def test_matcher_course_numbers_and_custom_label(tmp_path):
    rows = [
        _section("2027-SP", "4012", "BIOL", "110L", "Biology Lab"),
        _section("2027-SP", "4013", "HIST", "210", "Modern Europe"),
    ]
    sync(CSVAdapter(directory=_write(tmp_path, TERMS[:1], rows)))
    term = Term.objects.get(code="2027-SP")
    m = Matcher(term, crn_pattern=r"(?<!\d)\d{4}(?!\d)", crn_label="Class Nbr")
    assert m.match("HIST 210 Smith.docx").sections == [Section.objects.get(crn="4013")]
    assert m.match("BIOL110L_4012.docx").sections == [Section.objects.get(crn="4012")]
    found = m.match("syllabus.docx", "HIST 210\nClass Nbr: 4013\nWelcome")
    assert found.sections == [Section.objects.get(crn="4013")] and found.how == "section ID in the text"
    # The default label is CRN.
    assert Matcher(term, crn_pattern=r"\d{4}").match("x.docx", "CRN 4012").sections[0].crn == "4012"
    custom = Matcher(term, course_pattern=r"\d{3}L")
    assert custom.course_in("BIOL 110L notes") == ("BIOL", "110L")


@pytest.mark.django_db
def test_import_syllabi_rejects_bad_patterns(tmp_path, sample):
    from django.core.management.base import CommandError

    with pytest.raises(CommandError, match="--course-pattern"):
        call_command("import_syllabi", str(SAMPLE), "--term", "202702", "--course-pattern", "(")


# --- 5. Example adapter package ----------------------------------------------------------------


@pytest.mark.django_db
def test_example_adapter_package_syncs(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "examples" / "sis_adapter_example"))
    from syllabrary_sis_example.adapter import ExampleAdapter

    sync(ExampleAdapter(path=str(ROOT / "examples" / "sis_adapter_example" / "sample.json")))
    assert Section.objects.get().crn == "40123"
