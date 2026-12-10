"""Copy a whole term in one go, and the faculty help pages."""

from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from syllabrary.models import AuditEvent, Section, SiteSettings, Syllabus, SyllabusTemplate, Term
from tests.test_rich_templates import _start, alex  # noqa: F401  (fixtures)

URL = reverse("syllabrary:copy_term")
FALL = {"from": "202702", "to": "202708"}


@pytest.fixture
def spring(client, alex):  # noqa: F811
    """Alex's Spring 2027 ENGL 1101 syllabus, covering both sections, with their own attendance text."""
    s = _start(client, alex, ["20001", "20002"])
    s.content["attendance"] = "<p>Spring policy</p>"
    s.save()
    return s


def _fall_section(crn, number, course=None, modality="In person", crosslist_group=""):
    base = Section.objects.get(crn="30001")
    section = Section.objects.create(
        term=base.term,
        course=course or base.course,
        crn=crn,
        section_number=number,
        modality=modality,
        crosslist_group=crosslist_group,
    )
    section.instructors.set(base.instructors.all())
    return section


def test_preview_lists_the_plan_and_changes_nothing(client, alex, spring):  # noqa: F811
    resp = client.get(URL, FALL)
    plan = resp.context["plan"]
    assert [c.source for c in plan.copies] == [spring]
    assert [s.crn for s in plan.copies[0].sections] == ["30001"]
    html = resp.content.decode()
    assert "Check and copy" in html and "Copy 1 syllabus" in html and 'name="copy"' in html
    assert Syllabus.objects.count() == 1


def test_copy_makes_drafts_reports_them_and_is_audited(client, alex, spring):  # noqa: F811
    key = client.get(URL, FALL).context["plan"].copies[0].key
    resp = client.post(URL, {**FALL, "copy": [key]})
    assert resp.status_code == 200
    copy = Syllabus.objects.get(term__code="202708")
    assert copy.copied_from == spring and copy.status == Syllabus.Status.DRAFT and copy.owner == alex
    assert copy.content["attendance"] == "<p>Spring policy</p>"
    assert list(copy.sections.values_list("crn", flat=True)) == ["30001"]
    html = resp.content.decode()
    assert "1 draft made for Fall 2027" in html and reverse("syllabrary:edit_step", args=[copy.uuid, 1]) in html
    event = AuditEvent.objects.filter(event="syllabus.bulk_copied").get()
    assert event.username == "alex" and event.details["created"] == "1" and event.details["to_term"] == "202708"
    assert AuditEvent.objects.filter(event="syllabus.created").count() == 2
    # Doing it again copies nothing: the section has a syllabus now.
    assert "Nothing to copy yet" in client.get(URL, FALL).content.decode()
    assert client.post(URL, {**FALL, "copy": [key]}).status_code == 400
    assert Syllabus.objects.filter(term__code="202708").count() == 1
    # A new section added later is offered; the covered one is listed as skipped.
    _fall_section("30003", "02")
    plan = client.get(URL, FALL).context["plan"]
    assert [[s.crn for s in c.sections] for c in plan.copies] == [["30003"]]
    assert [s.crn for s in plan.covered] == ["30001"]
    assert "Already have a syllabus" in client.get(URL, FALL).content.decode()


def test_sections_are_matched_by_delivery_mode(client, alex):  # noqa: F811
    in_person = _start(client, alex, ["20001"])
    Section.objects.filter(crn="20002").update(modality="Online")
    online = _start(client, alex, ["20002"])
    _fall_section("30002", "W1", modality="Online")
    _fall_section("30003", "02")
    plan = client.get(URL, FALL).context["plan"]
    groups = {c.source: sorted(s.crn for s in c.sections) for c in plan.copies}
    assert groups == {in_person: ["30001", "30003"], online: ["30002"]}


def test_separate_syllabus_for_each_section(client, alex, spring):  # noqa: F811
    _fall_section("30003", "02")
    plan = client.get(URL, {**FALL, "separate": "1"}).context["plan"]
    assert [[s.crn for s in c.sections] for c in plan.copies] == [["30001"], ["30003"]]
    resp = client.post(URL, {**FALL, "separate": "1", "copy": [c.key for c in plan.copies]})
    assert "2 drafts made" in resp.content.decode()
    assert Syllabus.objects.filter(term__code="202708").count() == 2


def test_courses_without_an_earlier_syllabus_and_unticked_copies(client, alex, spring):  # noqa: F811
    math = Section.objects.get(crn="20010").course
    _fall_section("30010", "01", course=math)
    plan = client.get(URL, FALL).context["plan"]
    assert [s.crn for s in plan.no_source] == ["30010"]
    assert "No Spring 2027 syllabus to copy" in client.get(URL, FALL).content.decode()
    resp = client.post(URL, FALL)  # nothing ticked
    assert resp.status_code == 400 and "Tick at least one" in resp.content.decode()
    assert not Syllabus.objects.filter(term__code="202708").exists()


def test_cross_listed_sections_share_one_copy(client, alex):  # noqa: F811
    Section.objects.filter(crn__in=["20001", "20010"]).update(crosslist_group="X1")
    Section.objects.get(crn="20010").instructors.add(*Section.objects.get(crn="20001").instructors.all())
    spring = _start(client, alex, ["20001", "20010"])
    math = Section.objects.get(crn="20010").course
    Section.objects.filter(crn="30001").update(crosslist_group="X9")
    _fall_section("30010", "01", course=math, crosslist_group="X9")
    plan = client.get(URL, FALL).context["plan"]
    assert len(plan.copies) == 1 and plan.copies[0].source == spring
    assert sorted(s.crn for s in plan.copies[0].sections) == ["30001", "30010"]


def test_bad_terms_and_other_peoples_syllabi(client, alex, spring):  # noqa: F811
    assert "Pick two different terms" not in client.get(URL).content.decode()
    resp = client.get(URL, {"from": "202708", "to": "202708"})
    assert "Pick a term to copy from" in resp.content.decode()  # Alex has no Fall syllabi to copy from
    resp = client.get(URL, {"from": "nope", "to": "202708"})
    assert resp.context["plan"] is None and "Pick a term" in resp.content.decode()
    # Someone else sees neither Alex's syllabi nor Alex's sections.
    sam = get_user_model().objects.create_user("sam", password="pw-for-tests-only")
    client.force_login(sam)
    resp = client.get(URL, FALL)
    assert resp.context["plan"] is None and "Nothing to copy yet" in resp.content.decode()


def test_same_term_gives_an_error(client, alex, spring):  # noqa: F811
    Term.objects.filter(code="202702").update(end_date="2099-01-01")
    _fall = Section.objects.get(crn="30001")
    _fall.term = Term.objects.get(code="202702")
    _fall.crn = "29999"
    _fall.save()
    resp = client.get(URL, {"from": "202702", "to": "202702"})
    assert "Pick two different terms" in resp.content.decode()


def test_no_template_stops_cleanly(client, alex, spring):  # noqa: F811
    key = client.get(URL, FALL).context["plan"].copies[0].key
    with mock.patch.object(SyllabusTemplate, "default", return_value=None):
        resp = client.post(URL, {**FALL, "copy": [key]}, follow=False)
    assert not Syllabus.objects.filter(term__code="202708").exists()
    assert resp.status_code == 200


def test_my_syllabi_offers_copy_a_whole_term(client, alex, spring):  # noqa: F811
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "Copy all your Spring 2027 syllabi into your Fall 2027 sections" in html
    assert f"{URL}?from=202702&amp;to=202708" in html
    client.post(URL, {**FALL, "copy": [f"{spring.pk}-c{spring.course_id}"]})
    assert "New term?" not in client.get(reverse("syllabrary:my_syllabi")).content.decode()


def test_copy_a_whole_term_needs_sign_in(client, db):
    resp = client.get(URL)
    assert resp.status_code == 302 and "login" in resp.url


# --- Help ---------------------------------------------------------------------


def test_help_page_is_public_and_follows_site_settings(client, db):
    resp = client.get(reverse("syllabrary:help"))
    html = resp.content.decode()
    assert resp.status_code == 200
    for anchor in ("start", "copy-term", "share", "publish", "revise", "versions", "lms", "contact"):
        assert f'id="{anchor}"' in html
    assert 'id="cv"' not in html  # CVs are off by default
    assert "Choose <strong>Publish</strong>" in html
    site = SiteSettings.load()
    site.faculty_can_share = False
    site.faculty_cvs = True
    site.require_review = True
    site.help_contact = "help@example.edu"
    site.save()
    html = client.get(reverse("syllabrary:help")).content.decode()
    assert 'id="share"' not in html and 'id="cv"' in html
    assert "Submit for review" in html and 'href="mailto:help@example.edu"' in html


def test_help_panel_on_faculty_pages(client, alex, spring):  # noqa: F811
    SiteSettings.objects.filter(pk=1).update(faculty_cvs=True)
    help_url = reverse("syllabrary:help")
    pages = [
        reverse("syllabrary:my_syllabi"),
        reverse("syllabrary:edit_step", args=[spring.uuid, 1]),
        reverse("syllabrary:review", args=[spring.uuid]),
        reverse("syllabrary:copy_forward", args=[spring.uuid]),
        reverse("syllabrary:sharing", args=[spring.uuid]),
        reverse("syllabrary:discard", args=[spring.uuid]),
        reverse("syllabrary:my_cv"),
        URL,
    ]
    for page in pages:
        html = client.get(page).content.decode()
        assert 'class="help-panel"' in html and f'href="{help_url}#' in html, page
        assert f'<a href="{help_url}"' in html  # the Help link in the menu
    # Hidden topics are left out of the panel too.
    SiteSettings.objects.filter(pk=1).update(faculty_can_share=False)
    assert f"{help_url}#share" not in client.get(reverse("syllabrary:my_syllabi")).content.decode()


def test_quick_start_page(client, db):
    site = SiteSettings.load()
    site.institution_name = "Example University"
    site.save()
    resp = client.get(reverse("syllabrary:quick_start"), HTTP_HOST="testserver")
    html = resp.content.decode()
    assert resp.status_code == 200
    assert "Faculty quick start" in html and "Example University" in html
    assert "data-print" in html and "print.js" in html and "onclick" not in html
    assert "testserver/help/" in html and "quick-start-page" in html


def test_default_terms_skip_a_term_with_nothing_else_to_copy_from(client, alex):  # noqa: F811
    """Alex's only syllabus is in Spring, which still has a section waiting: suggest Spring into Fall."""
    _start(client, alex, ["20001"])
    from syllabrary import bulk_copy

    source, target = bulk_copy.default_terms(alex)
    assert (source.code, target.code) == ("202702", "202708")
    resp = client.get(URL)
    assert resp.context["chosen_from"].code == "202702" and resp.context["chosen_to"].code == "202708"
