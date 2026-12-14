"""Faculty tester feedback: unsaved-changes warning, locked policy sections,
required course schedule, public CVs that work and can be found, and course
learning outcomes prefilled from the SIS or a CSV."""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from integrations.sis.banner_ssb import parse_syllabus_outcomes
from integrations.sis.base import outcome_lines
from integrations.sis.csv_adapter import CSVAdapter
from syllabrary.models import (
    Course,
    FacultyProfile,
    Instructor,
    Section,
    SharedSection,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
)
from syllabrary.sync import sync
from tests.test_banner_ssb import ROUTES
from tests.test_banner_ssb import adapter as banner_adapter
from tests.test_sis import SAMPLE

SYLLABUS_TAB = """<section aria-labelledby="syllabus">
  <span class="status-bold">Learning Objectives:</span> <br/> 1. Explain the causes of the Civil War.
2. Compare primary sources. <br/><br/>
  <span class="status-bold">Required Materials:</span> <br/> Test Required Materials <br/><br/>
  <span class="status-bold">Technical Requirements:</span> <br/> Test Technical Reqs <br/><br/>
</section>"""


@pytest.fixture
def alex(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("alex", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="900000001").update(user=user)
    return user


def _start(client, user, crn="20001"):
    client.force_login(user)
    client.post(reverse("syllabrary:start"), {"sections": [Section.objects.get(crn=crn).pk]})
    return Syllabus.objects.get(owner=user)


def _step(syllabus, key):
    return [s.key for s in syllabus.template.sections.all()].index(key) + 1


# --- Unsaved changes ---------------------------------------------------------------


def test_editor_and_cv_forms_warn_about_unsaved_changes(client, alex):
    site = SiteSettings.load()
    site.faculty_cvs = True
    site.save()
    s = _start(client, alex)
    html = client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).content.decode()
    assert "data-unsaved-warning" in html and "unsaved.js" in html
    cv = client.get(reverse("syllabrary:my_cv")).content.decode()
    assert "data-unsaved-warning" in cv and "unsaved.js" in cv


def test_save_and_continue_goes_to_the_link_only_on_this_site(client, alex):
    s = _start(client, alex)
    url = reverse("syllabrary:edit_step", args=[s.uuid, 1])
    target = reverse("syllabrary:edit_step", args=[s.uuid, 3])
    resp = client.post(url, {"answer": "<p>New text</p>", "action": "save", "next": target})
    assert resp.url == target
    s.refresh_from_db()
    assert s.content["course_info"] == "<p>New text</p>"
    resp = client.post(url, {"answer": "<p>x</p>", "action": "save", "next": "https://evil.example/"})
    assert resp.url == url


# --- Policies and schedule ------------------------------------------------------------


def test_policy_sections_are_locked_and_filled_from_shared_text(client, alex):
    SharedSection.objects.create(
        name="Integrity", section_key="academic_integrity", mode="locked", text="<p>Our honor code applies.</p>"
    )
    s = _start(client, alex)
    step = _step(s, "academic_integrity")
    url = reverse("syllabrary:edit_step", args=[s.uuid, step])
    html = client.get(url).content.decode()
    assert "Our honor code applies." in html and "can't be edited" in html
    assert 'name="answer"' not in html
    client.post(url, {"answer": "<p>My own version</p>", "action": "save"})
    s.refresh_from_db()
    assert "academic_integrity" not in s.content
    texts = [p["text"] for p in s.raw_parts(s.template.sections.get(key="academic_integrity"))]
    assert texts == ["<p>Our honor code applies.</p>"]


def test_locked_policy_hides_text_an_instructor_wrote_earlier(client, alex):
    s = _start(client, alex)
    s.content["title_ix"] = "<p>Old instructor wording</p>"
    section = s.template.sections.get(key="title_ix")
    assert section.locked
    assert s.raw_parts(section) == []


def test_locked_section_without_text_tells_faculty_it_is_coming(client, alex):
    s = _start(client, alex)
    html = client.get(reverse("syllabrary:edit_step", args=[s.uuid, _step(s, "title_ix")])).content.decode()
    assert "Not provided yet: ask your administrator" in html
    assert "Added by your institution" in html


def test_course_schedule_is_required(client, alex):
    s = _start(client, alex)
    assert "schedule" in [m.key for m in s.missing_required()]


# --- CVs -------------------------------------------------------------------------------


@pytest.fixture
def cvs_on(db):
    site = SiteSettings.load()
    site.faculty_cvs = True
    site.save()


def test_public_cv_with_only_a_title_is_shown(client, alex, cvs_on):
    client.force_login(alex)
    resp = client.post(
        reverse("syllabrary:my_cv"), {"action": "save", "public": "on", "title": "Professor of English"}, follow=True
    )
    html = resp.content.decode()
    assert "It is public on your instructor page" in html
    assert "View your public instructor page" in html
    page = client.get(alex.instructor.get_absolute_url()).content.decode()
    assert "Professor of English" in page


def test_public_but_empty_cv_explains_why_it_is_not_shown(client, alex, cvs_on):
    client.force_login(alex)
    html = client.post(reverse("syllabrary:my_cv"), {"action": "save", "public": "on"}, follow=True).content.decode()
    assert "nothing to show yet" in html and "Not shown yet" in html


def test_students_reach_cvs_from_the_syllabus_and_the_cv_list(client, alex, cvs_on):
    FacultyProfile.objects.create(instructor=alex.instructor, public=True, summary="I teach writing.")
    s = Syllabus.objects.create(
        course=Course.objects.get(subject="ENGL", number="1101"),
        term=Section.objects.get(crn="20001").term,
        owner=alex,
        template=SyllabusTemplate.default(),
        content={},
    )
    s.sections.set([Section.objects.get(crn="20001")])
    s.publish()
    detail = client.get(s.get_absolute_url()).content.decode()
    assert f"{alex.instructor.get_absolute_url()}#cv-heading" in detail
    listing = client.get(reverse("syllabrary:instructors")).content.decode()
    assert alex.instructor.name in listing
    assert "Faculty CVs" in client.get(reverse("syllabrary:browse")).content.decode()


def test_cv_list_hidden_when_cvs_are_off(client, alex):
    assert client.get(reverse("syllabrary:instructors")).status_code == 404
    assert "Faculty CVs" not in client.get(reverse("syllabrary:browse")).content.decode()


def test_private_cv_not_listed(client, alex, cvs_on):
    FacultyProfile.objects.create(instructor=alex.instructor, public=False, summary="Draft")
    assert alex.instructor.name not in client.get(reverse("syllabrary:instructors")).content.decode()


# --- Learning outcomes ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1. Explain x.\n2. Compare y.", "Explain x.\nCompare y."),
        ("1. Explain x. 2. Compare y.", "Explain x.\nCompare y."),
        ("&bull; Explain x. &bull; Compare y.", "Explain x.\nCompare y."),
        ("SLO1. Explain x. SLO2: Compare y.", "Explain x.\nCompare y."),
        ("Write clearly | Revise drafts", "Write clearly\nRevise drafts"),
        ("- Explain x\n\n- Compare y", "Explain x\nCompare y"),
        ("A paragraph about the course.", "A paragraph about the course."),
    ],
)
def test_outcome_lines(raw, expected):
    assert outcome_lines(raw) == expected


def test_banner_syllabus_tab_is_parsed():
    assert parse_syllabus_outcomes(SYLLABUS_TAB) == "Explain the causes of the Civil War.\nCompare primary sources."
    assert parse_syllabus_outcomes("<section> No Syllabus Information Available </section>") == ""


def test_banner_outcomes_are_optional_and_fetched_once_per_course(monkeypatch):
    ROUTES_WITH = {**ROUTES, "/ssb/searchResults/getSyllabus": lambda p, d: SYLLABUS_TAB}
    monkeypatch.setattr("tests.test_banner_ssb.ROUTES", ROUTES_WITH)
    off, _ = banner_adapter()
    assert all(not s.learning_outcomes for s in off.list_sections("202708"))
    assert not any(c[0].endswith("getSyllabus") for c in off.opener.calls)
    on, _ = banner_adapter(outcomes=True)
    sections = on.list_sections("202708")
    assert sections[0].learning_outcomes.startswith("Explain the causes")
    assert len([c for c in on.opener.calls if c[0].endswith("getSyllabus")]) == 2  # one per course


def test_sync_stores_outcomes_and_new_syllabi_start_with_them(client, alex):
    from integrations.sis.base import InstructorRecord, SectionRecord, SISAdapter, TermRecord

    term = Section.objects.get(crn="20001").term

    class WithOutcomes(SISAdapter):
        def list_terms(self):
            return [TermRecord(code=term.code, name=term.name)]

        def list_sections(self, term_code):
            if not self.wants_outcomes("ENGL", "1101"):
                return []
            return [
                SectionRecord(
                    term_code=term_code,
                    crn="20001",
                    subject="ENGL",
                    course_number="1101",
                    section_number="01",
                    title="English Composition I",
                    instructors=(InstructorRecord(external_id="900000001", name="Alex Example"),),
                    learning_outcomes="Write clearly\nRevise drafts",
                )
            ]

    result = sync(WithOutcomes(), [term.code])
    course = Course.objects.get(subject="ENGL", number="1101")
    assert course.learning_outcomes == "Write clearly\nRevise drafts"
    assert course.outcomes_checked and result.outcomes == 1
    s = _start(client, alex)
    assert s.content["learning_outcomes"] == "Write clearly\nRevise drafts"


def test_import_learning_outcomes_csv_and_prefill_drafts(tmp_path, alex):
    s = Syllabus.objects.create(
        course=Course.objects.get(subject="ENGL", number="1101"),
        term=Section.objects.get(crn="20001").term,
        owner=alex,
        template=SyllabusTemplate.default(),
        content={"learning_outcomes": "", "description": "<p>Mine</p>"},
    )
    kept = Syllabus.objects.create(
        course=s.course, term=s.term, owner=alex, template=s.template, content={"learning_outcomes": "My own outcome"}
    )
    path = tmp_path / "outcomes.csv"
    path.write_text(
        'subject,number,learning_outcomes\nENGL,1101,"1. Write clearly\n2. Revise drafts"\nNOPE,9999,Something\n',
        encoding="utf-8",
    )
    call_command("import_learning_outcomes", str(path), "--dry-run")
    assert Course.objects.get(subject="ENGL", number="1101").learning_outcomes == ""
    call_command("import_learning_outcomes", str(path))
    assert Course.objects.get(subject="ENGL", number="1101").learning_outcomes == "Write clearly\nRevise drafts"

    call_command("prefill_drafts")
    s.refresh_from_db()
    kept.refresh_from_db()
    assert s.content["learning_outcomes"] == "Write clearly\nRevise drafts"
    assert s.content["description"] == "<p>Mine</p>"  # never replaces what an instructor wrote
    assert kept.content["learning_outcomes"] == "My own outcome"
