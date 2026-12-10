"""Formatted text, shared (cascading) sections and copying a syllabus forward."""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary import richtext
from syllabrary.models import College, Department, Instructor, Section, SharedSection, Syllabus, TemplateSection
from syllabrary.sync import sync
from tests.test_sis import SAMPLE

# --- Sanitizing ------------------------------------------------------------------


def test_clean_keeps_allowed_formatting_and_drops_the_rest():
    html = richtext.clean(
        '<h1>Title</h1><p onclick="x()">Hi <b>bold</b> <i>it</i> <span style="color:red">red</span></p>'
        "<script>alert(1)</script><img src=x onerror=alert(1)><div>line</div>"
        '<p><a href="javascript:alert(1)">bad</a> <a href="https://example.edu">good</a></p>'
    )
    assert "<h3>Title</h3>" in html  # section titles are h2, so inner headings start at h3
    assert "<strong>bold</strong>" in html and "<em>it</em>" in html
    assert "<p>line</p>" in html
    for bad in ("script", "alert", "onclick", "style", "<img", "<span", "javascript:", "<div"):
        assert bad not in html
    assert '<a href="https://example.edu" rel="noopener noreferrer">good</a>' in html


def test_tables_keep_header_scope_and_get_a_scrollable_labelled_region():
    raw = (
        '<table><caption>Grade scale</caption><thead><tr><th scope="col">Grade</th>'
        '<th scope="bogus">Points</th></tr></thead><tbody><tr><td>A</td><td>90+</td></tr></tbody></table>'
    )
    assert 'scope="col"' in richtext.clean(raw) and "bogus" not in richtext.clean(raw)
    shown = richtext.render(raw)
    assert shown.startswith('<div class="table-scroll" role="region" tabindex="0" aria-label="Grade scale">')


def test_plain_text_becomes_paragraphs_and_empty_markup_is_blank():
    assert richtext.clean("One <two>\n\nThree") == "<p>One &lt;two&gt;</p>\n\n<p>Three</p>"
    assert richtext.is_blank("<p><br></p><table><tr><td> </td></tr></table>")
    assert richtext.clean("<p>&nbsp;</p><ul><li></li></ul>") == ""


# --- Editor ---------------------------------------------------------------------


@pytest.fixture
def alex(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_usg_template")
    user = get_user_model().objects.create_user("alex", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="900000001").update(user=user)
    return user


def _start(client, user, crns, **extra):
    client.force_login(user)
    ids = [Section.objects.get(crn=c).pk for c in crns]
    client.post(reverse("syllabrary:start"), {"sections": ids, **extra})
    return Syllabus.objects.order_by("-pk").first()


def _step(syllabus, key):
    return [s.key for s in syllabus.template.sections.all()].index(key) + 1


def test_formatted_answer_is_sanitized_on_save_and_shown(client, alex):
    s = _start(client, alex, ["20001"])
    n = _step(s, "attendance")
    page = client.get(reverse("syllabrary:edit_step", args=[s.uuid, n])).content.decode()
    assert "data-rich" in page and "richtext.js" in page
    client.post(
        reverse("syllabrary:edit_step", args=[s.uuid, n]),
        {
            "answer": "<h2>Absences</h2><ul><li>Three free</li></ul><script>x</script>",
            "action": "save",
        },
    )
    s.refresh_from_db()
    assert s.content["attendance"] == "<h3>Absences</h3><ul><li>Three free</li></ul>"
    detail = client.get(s.get_absolute_url()).content.decode()
    assert "<h3>Absences</h3><ul><li>Three free</li></ul>" in detail


def test_list_sections_stay_plain_text(client, alex):
    s = _start(client, alex, ["20001"])
    n = _step(s, "learning_outcomes")
    page = client.get(reverse("syllabrary:edit_step", args=[s.uuid, n])).content.decode()
    assert "data-rich" not in page
    client.post(
        reverse("syllabrary:edit_step", args=[s.uuid, n]), {"answer": "<b>Analyze</b>\nWrite", "action": "save"}
    )
    s.refresh_from_db()
    detail = client.get(s.get_absolute_url()).content.decode()
    assert "<li>&lt;b&gt;Analyze&lt;/b&gt;</li>" in detail


def test_empty_formatting_does_not_count_as_an_answer(client, alex):
    s = _start(client, alex, ["20001"])
    client.post(
        reverse("syllabrary:edit_step", args=[s.uuid, _step(s, "attendance")]),
        {"answer": "<p><br></p>", "action": "save"},
    )
    s.refresh_from_db()
    assert s.content["attendance"] == ""
    assert "attendance" in {t.key for t in s.missing_required()}


# --- Shared sections ------------------------------------------------------------


@pytest.fixture
def units(db):
    college = College.objects.create(name="College of Letters")
    english = Department.objects.create(name="English Dept", college=college, subjects="ENGL, WRIT")
    math = Department.objects.create(name="Math Dept", college=college, subjects="MATH")
    return college, english, math


def test_locked_shared_text_stacks_broadest_first_above_faculty_text(client, alex, units):
    college, english, math = units
    SharedSection.objects.create(name="Inst", section_key="attendance", text="<p>INSTITUTION TEXT</p>")
    SharedSection.objects.create(name="Col", college=college, section_key="attendance", text="<p>COLLEGE TEXT</p>")
    SharedSection.objects.create(name="Dept", department=english, section_key="attendance", text="<p>DEPT TEXT</p>")
    SharedSection.objects.create(name="Other", department=math, section_key="attendance", text="<p>MATH TEXT</p>")
    SharedSection.objects.create(name="Off", section_key="attendance", text="<p>OFF</p>", active=False)

    s = _start(client, alex, ["20001"])
    n = _step(s, "attendance")
    page = client.get(reverse("syllabrary:edit_step", args=[s.uuid, n])).content.decode()
    assert "Provided by College of Letters" in page and "Provided by English Dept" in page
    client.post(reverse("syllabrary:edit_step", args=[s.uuid, n]), {"answer": "MY OWN TEXT", "action": "save"})

    detail = client.get(s.get_absolute_url()).content.decode()
    order = [detail.index(t) for t in ("INSTITUTION TEXT", "COLLEGE TEXT", "DEPT TEXT", "MY OWN TEXT")]
    assert order == sorted(order)
    assert "MATH TEXT" not in detail and "OFF" not in detail


def test_locked_shared_text_satisfies_a_required_section(client, alex):
    SharedSection.objects.create(name="AI", section_key="academic_integrity", text="<p>Be honest.</p>")
    s = _start(client, alex, ["20001"])
    assert "academic_integrity" not in {t.key for t in s.missing_required()}


def test_most_specific_editable_text_is_the_starting_point(client, alex, units):
    college, english, _ = units
    SharedSection.objects.create(
        name="C",
        college=college,
        section_key="attendance",
        mode=SharedSection.Mode.EDITABLE,
        text="<p>COLLEGE START</p>",
    )
    SharedSection.objects.create(
        name="D",
        department=english,
        section_key="attendance",
        mode=SharedSection.Mode.EDITABLE,
        text="<p>DEPT START</p>",
    )
    s = _start(client, alex, ["20001"])
    assert s.content["attendance"] == "<p>DEPT START</p>"
    # Faculty can change it.
    client.post(
        reverse("syllabrary:edit_step", args=[s.uuid, _step(s, "attendance")]),
        {"answer": "<p>Changed</p>", "action": "save"},
    )
    s.refresh_from_db()
    assert s.content["attendance"] == "<p>Changed</p>"


def test_locked_template_section_cannot_be_overwritten(client, alex):
    TemplateSection.objects.filter(key="academic_integrity").update(locked=True, boilerplate="<p>FIXED</p>")
    s = _start(client, alex, ["20001"])
    n = _step(s, "academic_integrity")
    client.post(reverse("syllabrary:edit_step", args=[s.uuid, n]), {"answer": "HACKED", "action": "save"})
    s.refresh_from_db()
    assert "academic_integrity" not in s.content
    assert "FIXED" in client.get(s.get_absolute_url()).content.decode()


def test_shared_section_admin_offers_template_keys_and_sanitizes(client, alex):
    admin = get_user_model().objects.create_superuser("root", "", "pw-for-tests-only")
    client.force_login(admin)
    page = client.get(reverse("admin:syllabrary_sharedsection_add")).content.decode()
    assert 'value="attendance"' in page and "richtext.js" in page
    resp = client.post(
        reverse("admin:syllabrary_sharedsection_add"),
        {
            "name": "X",
            "college": "",
            "department": "",
            "section_key": "attendance",
            "mode": "locked",
            "text": "<p>ok<script>bad()</script></p>",
            "active": "on",
        },
    )
    assert resp.status_code == 302
    assert SharedSection.objects.get().text == "<p>ok</p>"


# --- Copying forward ------------------------------------------------------------


@pytest.fixture
def next_term(alex):
    """Alex teaches ENGL 1101 again in Fall 2027 in the sample schedule."""
    return Section.objects.get(crn="30001", term__code="202708")


def test_copy_forward_from_my_syllabi(client, alex, next_term):
    s = _start(client, alex, ["20001"])
    s.content["attendance"] = "<p>Old policy</p>"
    s.save()
    resp = client.get(reverse("syllabrary:copy_forward", args=[s.uuid]))
    assert list(resp.context["form"].fields["sections"].queryset) == [next_term]
    assert "Fall 2027" in resp.content.decode()
    resp = client.post(reverse("syllabrary:copy_forward", args=[s.uuid]), {"sections": [next_term.pk]})
    copy = Syllabus.objects.get(term=next_term.term)
    assert resp.url == reverse("syllabrary:edit_step", args=[copy.uuid, 1])
    assert copy.content["attendance"] == "<p>Old policy</p>"
    assert copy.copied_from == s and copy.status == Syllabus.Status.DRAFT
    assert "Copied from" in client.get(reverse("syllabrary:my_syllabi")).content.decode()


def test_copy_forward_refuses_other_courses_and_other_peoples_syllabi(client, alex, next_term):
    s = _start(client, alex, ["20001"])
    math = Section.objects.get(crn="20010")
    resp = client.post(reverse("syllabrary:copy_forward", args=[s.uuid]), {"sections": [math.pk]})
    assert resp.status_code == 400
    other = get_user_model().objects.create_user("sam", password="pw-for-tests-only")
    client.force_login(other)
    assert client.get(reverse("syllabrary:copy_forward", args=[s.uuid])).status_code == 404


def test_start_can_skip_copying_the_previous_syllabus(client, alex, next_term):
    s = _start(client, alex, ["20001"])
    s.content["attendance"] = "<p>Old policy</p>"
    s.save()
    fresh = _start(client, alex, ["30001"], start_from="blank")
    assert "attendance" not in fresh.content and fresh.copied_from is None


def test_start_copies_previous_by_default(client, alex, next_term):
    s = _start(client, alex, ["20001"])
    s.content["attendance"] = "<p>Old policy</p>"
    s.save()
    copy = _start(client, alex, ["30001"])
    assert copy.content["attendance"] == "<p>Old policy</p>" and copy.copied_from == s


def test_shared_section_is_for_a_college_or_a_department_not_both(units):
    from django.core.exceptions import ValidationError

    college, english, _ = units
    item = SharedSection(name="Both", college=college, department=english, section_key="attendance", text="x")
    with pytest.raises(ValidationError):
        item.full_clean()
