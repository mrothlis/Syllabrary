"""Data safety: schedule syncs that can't hide other terms, republishing that
stays small, and a public archive that can't be deleted by accident."""

import io
from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import ProtectedError
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from integrations.sis.base import SectionRecord, SISAdapter, TermRecord
from integrations.sis.csv_adapter import CSVAdapter
from syllabrary import versions
from syllabrary.importer import ImportError_, import_uploaded
from syllabrary.models import (
    Course,
    Department,
    Section,
    SharedSection,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
    SyllabusVersion,
    TemplateSection,
    Term,
)
from syllabrary.sync import SyncError, sync
from tests.test_sis import SAMPLE

TERMS_HEADER = "code,name,start_date,end_date\n"
SECTIONS_HEADER = "term_code,crn,subject,course_number,section_number,title,instructor_ids,instructor_names\n"


def write(folder, terms, sections):
    folder.mkdir(exist_ok=True)
    (folder / "terms.csv").write_text(TERMS_HEADER + terms, encoding="utf-8")
    (folder / "sections.csv").write_text(SECTIONS_HEADER + sections, encoding="utf-8")
    return folder


def rows(term, crns, subject="ENGL"):
    return "".join(f"{term},{c},{subject},1101,{c[-2:]},English,P1,Pat One\n" for c in crns)


TWO_TERMS = "A,Term A,2026-01-10,2099-05-01\nB,Term B,2026-08-10,2099-12-01\n"


# --- 1. A sync only touches the terms it was given ---------------------------------


@pytest.mark.django_db
def test_csv_with_one_term_leaves_other_terms_listed(tmp_path):
    sync(CSVAdapter(directory=write(tmp_path / "1", TWO_TERMS, rows("A", ["101", "102"]) + rows("B", ["201"]))))
    # Next export holds only term A.
    write(tmp_path / "2", "A,Term A,2026-01-10,2099-05-01\n", rows("A", ["101", "102"]))
    result = sync(CSVAdapter(directory=tmp_path / "2"))
    assert result.dropped == 0
    b = Section.objects.get(crn="201")
    assert b.listed is True and b.sis_changed is None


@pytest.mark.django_db
def test_header_only_sections_file_drops_nothing_without_allow_drop(tmp_path):
    sync(CSVAdapter(directory=write(tmp_path / "1", TWO_TERMS, rows("A", ["101", "102"]))))
    folder = write(tmp_path / "2", TWO_TERMS, "")
    result = sync(CSVAdapter(directory=folder))
    assert result.dropped == 0 and result.held_back == 2
    assert "Term A" in result.warnings[0] and "--allow-drop" in result.warnings[0]
    assert Section.objects.filter(listed=True).count() == 2
    assert sync(CSVAdapter(directory=folder), allow_drop=True).dropped == 2


@pytest.mark.django_db
def test_drop_guard_holds_back_a_large_share_but_allows_a_few(tmp_path):
    crns = [str(100 + i) for i in range(20)]
    sync(CSVAdapter(directory=write(tmp_path / "1", TWO_TERMS, rows("A", crns))))
    # 3 of 20 gone (15%): normal cancellations.
    assert sync(CSVAdapter(directory=write(tmp_path / "2", TWO_TERMS, rows("A", crns[3:])))).dropped == 3
    # 8 more of the 17 still listed gone (47%): held back.
    result = sync(CSVAdapter(directory=write(tmp_path / "3", TWO_TERMS, rows("A", crns[11:]))))
    assert result.dropped == 0 and result.held_back == 8 and result.warnings


@pytest.mark.django_db
def test_sync_command_warns_and_allow_drop_marks_them(tmp_path, settings):
    sync(CSVAdapter(directory=write(tmp_path / "1", TWO_TERMS, rows("A", ["101", "102"]))))
    settings.SIS_CSV_DIR = str(write(tmp_path / "2", TWO_TERMS, ""))
    out, err = io.StringIO(), io.StringIO()
    call_command("sync_sis", stdout=out, stderr=err)
    assert "0 no longer listed" in out.getvalue() and "--allow-drop" in err.getvalue()
    assert "course descriptions" not in out.getvalue()  # the CSV adapter fetches none
    call_command("sync_sis", "--allow-drop", stdout=out, stderr=io.StringIO())
    assert not Section.objects.filter(listed=True).exists()


class LiveAdapter(SISAdapter):
    """Like Banner: offers every term it has ever had, with no dates."""

    name = "live"

    def __init__(self):
        super().__init__()
        self.asked = []

    def list_terms(self):
        return [TermRecord("OLD", "Old term"), TermRecord("NOW", "Current term")]

    def list_sections(self, term_code):
        self.asked.append(term_code)
        return [SectionRecord(term_code, f"{term_code}1", "ENGL", "1101", "01", "English")]


@pytest.mark.django_db
def test_live_adapter_syncs_only_terms_that_have_not_ended(settings):
    Term.objects.create(code="OLD", name="Old term", end_date=timezone.localdate() - timedelta(days=1))
    adapter = LiveAdapter()
    sync(adapter)
    assert adapter.asked == ["NOW"]  # no dates: assumed current

    settings.SIS_SYNC_TERMS = ["OLD"]
    adapter = LiveAdapter()
    sync(adapter)
    assert adapter.asked == ["OLD"]


# --- 2. Bad rows give row-numbered errors, not a server error ---------------------------


@pytest.mark.django_db
def test_duplicate_crn_is_a_row_numbered_error_and_nothing_is_saved(tmp_path):
    folder = write(tmp_path / "1", TWO_TERMS, rows("A", ["101", "102", "101"]))
    with pytest.raises(SyncError) as e:
        sync(CSVAdapter(directory=folder))
    assert "sections.csv row 4" in str(e.value) and "row 2" in str(e.value) and "CRN 101" in str(e.value)
    assert not Term.objects.exists() and not Section.objects.exists()


@pytest.mark.django_db
def test_repeated_crn_from_a_live_adapter_updates_instead_of_crashing():
    class Repeats(LiveAdapter):
        def list_terms(self):
            return [TermRecord("NOW", "Now")]

    # check_records refuses repeats, so call the save step directly as a direct caller could.
    from syllabrary import sync as sync_module

    Term.objects.create(code="NOW", name="Now")
    record = SectionRecord("NOW", "9", "ENGL", "1101", "01", "English")
    adapter = Repeats()
    adapter.list_sections = lambda code: [record, record]
    original = sync_module.check_records
    sync_module.check_records = lambda records: None
    try:
        result = sync_module.sync_sections(adapter, "NOW")
    finally:
        sync_module.check_records = original
    assert result.new == 1 and Section.objects.count() == 1


@pytest.mark.django_db
def test_too_long_values_and_bad_dates_name_the_row_and_column(tmp_path):
    folder = write(tmp_path / "1", TWO_TERMS, "A,101,ENGL,1101,ABCDEFGHIJKLMNOP,English,,\n")
    with pytest.raises(SyncError, match=r"row 2: section_number .* the most is 10"):
        sync(CSVAdapter(directory=folder))
    folder = write(tmp_path / "2", "A,Term A,01/10/2026,\n", "")
    with pytest.raises(ValueError, match=r"terms.csv row 2, column start_date: '01/10/2026' is not a date"):
        sync(CSVAdapter(directory=folder))


@pytest.mark.django_db
def test_semicolon_separated_files_are_read(tmp_path):
    folder = tmp_path / "semi"
    folder.mkdir()
    (folder / "terms.csv").write_text("code;name\nA;Term A\n", encoding="utf-8")
    (folder / "sections.csv").write_text(
        "term_code;crn;subject;course_number;section_number;title\nA;101;engl;1101;01;English\n", encoding="utf-8"
    )
    assert sync(CSVAdapter(directory=folder)).new == 1
    assert Course.objects.get().subject == "ENGL"


@pytest.mark.django_db
def test_upload_with_duplicate_crn_shows_a_message(tmp_path):
    def upload(name, text):
        return SimpleUploadedFile(name, text.encode())

    with pytest.raises(ImportError_, match="CRN 101 appears twice"):
        import_uploaded(
            upload("terms.csv", TERMS_HEADER + TWO_TERMS),
            upload("sections.csv", SECTIONS_HEADER + rows("A", ["101", "101"])),
        )


@pytest.mark.django_db
def test_import_page_warns_when_drops_are_held_back(client, tmp_path):
    staff = get_user_model().objects.create_user("staff", password="x-test-pass-123", is_staff=True)
    client.force_login(staff)
    sync(CSVAdapter(directory=write(tmp_path / "1", TWO_TERMS, rows("A", ["101", "102"]))))

    def post(**extra):
        data = {
            "terms": SimpleUploadedFile("terms.csv", (TERMS_HEADER + TWO_TERMS).encode()),
            "sections": SimpleUploadedFile("sections.csv", SECTIONS_HEADER.encode()),
            **extra,
        }
        return client.post(reverse("syllabrary:import_schedule"), data, follow=True).content.decode()

    page = post()
    assert "0 no longer listed" in page and "none were marked as no longer listed" in page
    assert Section.objects.filter(listed=True).count() == 2
    assert "2 no longer listed" in post(allow_drop="1")
    assert "nothing is deleted" not in client.get(reverse("syllabrary:import_schedule")).content.decode()


# --- 3. sync_sis explains common mistakes -----------------------------------------------


@pytest.mark.django_db
def test_sync_command_explains_mistakes_without_tracebacks(tmp_path, settings):
    with pytest.raises(CommandError, match="Unknown SIS adapter 'nope'.*Check SIS_ADAPTER"):
        call_command("sync_sis", "--adapter", "nope")
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "terms.csv").write_text("code,title\nA,Term A\n", encoding="utf-8")
    (folder / "sections.csv").write_text(SECTIONS_HEADER, encoding="utf-8")
    settings.SIS_CSV_DIR = str(folder)
    with pytest.raises(CommandError, match="terms.csv is missing the column"):
        call_command("sync_sis")
    settings.BANNER_SSB_URL = ""
    with pytest.raises(CommandError, match="Banner class search: Set BANNER_SSB_URL"):
        call_command("sync_sis", "--adapter", "banner_ssb")


# --- 7. No sample data by default -----------------------------------------------------------


@pytest.mark.django_db
def test_csv_sync_without_a_folder_says_to_set_sis_csv_dir(settings):
    settings.SIS_CSV_DIR = ""
    with pytest.raises(CommandError, match="Set SIS_CSV_DIR"):
        call_command("sync_sis")
    assert not Term.objects.exists()


@pytest.mark.django_db
def test_setup_demo_loads_the_bundled_sample_without_sis_csv_dir(settings):
    settings.SIS_CSV_DIR = ""
    call_command("setup_demo", stdout=io.StringIO())
    assert Term.objects.filter(code="202702").exists()


# --- 4. Republishing after shared text changes stays small ---------------------------------


@pytest.fixture
def two_subjects(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    owner = get_user_model().objects.create_user("owner", password="pw-for-tests-only")
    made = {}
    for section in Section.objects.select_related("course", "term").order_by("crn"):
        key = section.course.subject
        if key in made:
            continue
        s = Syllabus.objects.create(
            course=section.course,
            term=section.term,
            template=SyllabusTemplate.default(),
            owner=owner,
            content={"description": "<p>About.</p>"},
        )
        s.sections.set([section])
        s.publish()
        made[key] = s
    return made


def _versions(s):
    return SyllabusVersion.objects.filter(syllabus=s).count()


# These use real commits (transaction=True), so republishing runs just as it does on a live site.
REAL_COMMITS = pytest.mark.django_db(transaction=True)


@REAL_COMMITS
def test_department_text_republishes_only_that_departments_syllabi(two_subjects):
    engl, other = two_subjects["ENGL"], next(s for k, s in two_subjects.items() if k != "ENGL")
    dept = Department.objects.create(name="English", subjects="ENGL")
    SharedSection.objects.create(
        name="Dept", department=dept, section_key="additional_policies", text="<p>English policy.</p>"
    )
    assert _versions(engl) == 2 and _versions(other) == 1
    # Renaming the department changes no syllabus text, so nothing is even looked at.
    assert versions.scope_for(_reloaded_with_old(dept, name="English and Writing")) is None
    # Moving a subject into it does.
    assert versions.scope_for(_reloaded_with_old(dept, subjects="ENGL, MATH")).subjects == {"ENGL", "MATH"}


def _reloaded_with_old(obj, **changes):
    versions.remember_old(obj)
    for k, v in changes.items():
        setattr(obj, k, v)
    return obj


@REAL_COMMITS
def test_ended_terms_keep_their_published_wording(two_subjects):
    engl = two_subjects["ENGL"]
    ended = Term.objects.create(code="201902", name="Spring 2019", end_date=date(2019, 5, 1))
    Syllabus.objects.filter(pk=engl.pk).update(term=ended)
    SharedSection.objects.create(name="All", section_key="academic_integrity", text="<p>Be honest.</p>")
    assert _versions(engl) == 1
    assert all(_versions(s) == 2 for k, s in two_subjects.items() if k != "ENGL")
    call_command("republish_shared_text", "--include-ended", stdout=io.StringIO())
    assert _versions(engl) == 2


@REAL_COMMITS
def test_big_changes_are_left_for_the_command(two_subjects, monkeypatch):
    monkeypatch.setattr(versions, "INLINE_LIMIT", 0)
    SharedSection.objects.create(name="All", section_key="academic_integrity", text="<p>Be honest.</p>")
    assert all(_versions(s) == 1 for s in two_subjects.values())
    assert SiteSettings.load().shared_text_pending is not None
    assert versions.take_deferred() == len(two_subjects)
    out = io.StringIO()
    call_command("republish_shared_text", stdout=out)
    assert f"{len(two_subjects)} got a new version" in out.getvalue()
    assert all(_versions(s) == 2 for s in two_subjects.values())
    assert SiteSettings.load().shared_text_pending is None


@REAL_COMMITS
def test_admin_says_how_to_finish_a_big_change(two_subjects, client, monkeypatch):
    monkeypatch.setattr(versions, "INLINE_LIMIT", 0)
    admin = get_user_model().objects.create_superuser("root", password="pw-for-tests-only")
    client.force_login(admin)
    page = client.post(
        reverse("admin:syllabrary_sharedsection_add"),
        {
            "name": "All",
            "section_key": "academic_integrity",
            "mode": "locked",
            "text": "<p>Be honest.</p>",
            "active": "on",
        },
        follow=True,
    ).content.decode()
    assert "republish_shared_text" in page


def test_republishing_loads_departments_once(two_subjects):
    for i in range(5):
        Department.objects.create(name=f"D{i}", subjects=f"X{i}")
    SharedSection.objects.create(name="All", section_key="academic_integrity", text="<p>Be honest.</p>")
    from django.db import connection

    with CaptureQueriesContext(connection) as queries:
        versions.republish_for_shared_text()
    department_queries = [q for q in queries if 'FROM "syllabrary_department"' in q["sql"]]
    assert len(department_queries) == 1


def test_template_refresh_keeps_admin_edits_unless_reset(db):
    call_command("load_starter_template")
    section = TemplateSection.objects.get(key="attendance")
    section.title = "Attendance and participation"
    section.save()
    section.delete()  # and one the admin removed comes back
    TemplateSection.objects.filter(key="grading").update(help_text="Our own help.")
    call_command("load_starter_template", stdout=io.StringIO())
    assert TemplateSection.objects.get(key="grading").help_text == "Our own help."
    assert TemplateSection.objects.filter(key="attendance").exists()
    call_command("load_starter_template", "--reset", stdout=io.StringIO())
    assert TemplateSection.objects.get(key="grading").help_text != "Our own help."


# --- 6. The public archive can't be deleted ---------------------------------------------------


def test_published_syllabus_cannot_be_deleted(two_subjects):
    with pytest.raises(ProtectedError):
        two_subjects["ENGL"].delete()


def test_admin_refuses_to_delete_published_syllabi(two_subjects, client):
    admin = get_user_model().objects.create_superuser("root", password="pw-for-tests-only")
    client.force_login(admin)
    engl = two_subjects["ENGL"]
    page = client.post(reverse("admin:syllabrary_syllabus_delete", args=[engl.pk]), {"post": "yes"}, follow=True)
    assert "Unpublish selected syllabi" in page.content.decode()
    page = client.post(
        reverse("admin:syllabrary_syllabus_changelist"),
        {"action": "delete_selected", "_selected_action": [engl.pk], "post": "yes"},
        follow=True,
    )
    assert "Nothing was deleted" in page.content.decode()
    assert Syllabus.objects.filter(pk=engl.pk).exists()
    draft = Syllabus.objects.create(
        course=engl.course, term=engl.term, template=engl.template, owner=engl.owner, content={}
    )
    client.post(
        reverse("admin:syllabrary_syllabus_changelist"),
        {"action": "delete_selected", "_selected_action": [draft.pk], "post": "yes"},
    )
    assert not Syllabus.objects.filter(pk=draft.pk).exists()


# --- 5. Admin syllabus page uses search boxes --------------------------------------------------


def test_admin_syllabus_page_does_not_list_every_section(two_subjects, client):
    admin = get_user_model().objects.create_superuser("root", password="pw-for-tests-only")
    client.force_login(admin)
    page = client.get(reverse("admin:syllabrary_syllabus_change", args=[two_subjects["ENGL"].pk])).content.decode()
    assert "admin-autocomplete" in page and "selectfilter" not in page.lower()


# --- 8. Fewer queries, and only sections that can still be started -------------------------------


def test_browse_page_does_not_query_instructors_per_syllabus(two_subjects, client, django_assert_max_num_queries):
    from django.db import connection

    client.get(reverse("syllabrary:browse"))  # first visit sets up site settings
    with CaptureQueriesContext(connection) as few:
        client.get(reverse("syllabrary:browse"))
    owner = two_subjects["ENGL"].owner
    for _ in range(6):
        s = Syllabus.objects.create(
            course=two_subjects["ENGL"].course,
            term=two_subjects["ENGL"].term,
            template=two_subjects["ENGL"].template,
            owner=owner,
            status=Syllabus.Status.PUBLISHED,
        )
        s.sections.set(two_subjects["ENGL"].sections.all())
    with CaptureQueriesContext(connection) as many:
        assert "Alex Example" in client.get(reverse("syllabrary:browse")).content.decode()
    assert len(many) == len(few)


def test_start_list_leaves_out_ended_terms_and_unlisted_sections(db):
    from syllabrary.views import _my_sections

    sync(CSVAdapter(directory=SAMPLE))
    staff = get_user_model().objects.create_user("staff", password="x-test-pass-123", is_staff=True)
    assert set(_my_sections(staff).values_list("crn", flat=True)) == {"20001", "20002", "20010", "20011", "30001"}
    Term.objects.filter(code="202702").update(end_date=date(2020, 5, 1))  # spring has ended
    Section.objects.filter(crn="30001").update(listed=False)  # dropped from the schedule
    assert not _my_sections(staff).exists()
