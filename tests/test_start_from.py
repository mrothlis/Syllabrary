"""Starting a syllabus: pick which earlier syllabus to copy, or the template."""

import pytest
from django.urls import reverse

from syllabrary.models import Instructor, Section, Syllabus
from tests.test_rich_templates import _start, alex, next_term  # noqa: F401  (fixtures)


@pytest.fixture
def math(alex):  # noqa: F811
    """Alex also teaches MATH 1111-01 in Spring 2027."""
    section = Section.objects.get(crn="20010")
    section.instructors.add(Instructor.objects.get(external_id="900000001"))
    section.course.learning_outcomes = "Solve linear equations."
    section.course.save()
    return section


def _page(client, user):
    client.force_login(user)
    return client.get(reverse("syllabrary:my_syllabi"))


def test_no_earlier_syllabi_means_no_copy_choice(client, alex):  # noqa: F811
    resp = _page(client, alex)
    assert "start_from" not in resp.context["form"].fields
    assert 'name="start_from"' not in resp.content.decode()
    # Starting still works and uses the template.
    s = _start(client, alex, ["20001"])
    assert s.copied_from is None


def test_choice_lists_every_earlier_syllabus_waiting_courses_first(client, alex, math):  # noqa: F811
    engl = _start(client, alex, ["20001"])
    resp = _page(client, alex)
    field = resp.context["form"].fields["start_from"]
    values = [v for v, _ in field.choices]
    # ENGL 1101 still has sections waiting (20002, 30001), so "most recent for the same course" is offered.
    assert values[:2] == ["blank", "previous"] and field.initial == "previous"
    group, options = field.choices[2]
    assert group.startswith("ENGL 1101") and options[0][0] == str(engl.uuid)
    assert "Spring 2027, section 01 (draft)" in options[0][1]
    html = resp.content.decode()
    assert 'name="start_from"' in html and "<optgroup" in html and 'aria-describedby="id_start_from_helptext"' in html


def test_no_most_recent_option_when_no_waiting_section_shares_a_course(client, alex, math):  # noqa: F811
    _start(client, alex, ["20010"])  # MATH; Alex has no other MATH sections waiting
    field = _page(client, alex).context["form"].fields["start_from"]
    values = [v for v, _ in field.choices]
    assert values[0] == "blank" and "previous" not in values and field.initial == "blank"
    assert [g for g, _ in field.choices[1:]] == ["MATH 1111: College Algebra"]


def test_copy_a_chosen_syllabus_from_another_course(client, alex, math):  # noqa: F811
    engl = _start(client, alex, ["20001"])
    engl.content.update(
        attendance="<p>My attendance policy</p>", description="Old ENGL text", learning_outcomes="Write essays."
    )
    engl.save()
    client.force_login(alex)
    resp = client.post(reverse("syllabrary:start"), {"sections": [math.pk], "start_from": str(engl.uuid)}, follow=True)
    copy = Syllabus.objects.get(course=math.course)
    assert copy.copied_from == engl
    assert copy.content["attendance"] == "<p>My attendance policy</p>"
    # Catalog text comes from the new course, not the copied one.
    assert copy.content["description"] == math.course.description
    assert copy.content["learning_outcomes"] == "Solve linear equations."
    assert "learning outcomes come from MATH 1111" in resp.content.decode()
    assert "Copied from ENGL 1101, Spring 2027" in client.get(reverse("syllabrary:my_syllabi")).content.decode()


def test_copy_a_chosen_syllabus_from_the_same_course_keeps_its_text(client, alex, next_term):  # noqa: F811
    engl = _start(client, alex, ["20001"])
    engl.content["description"] = "My own description"
    engl.save()
    client.force_login(alex)
    client.post(reverse("syllabrary:start"), {"sections": [next_term.pk], "start_from": str(engl.uuid)})
    copy = Syllabus.objects.get(term=next_term.term)
    assert copy.copied_from == engl and copy.content["description"] == "My own description"


def test_most_recent_with_nothing_for_that_course_starts_from_template(client, alex, math):  # noqa: F811
    _start(client, alex, ["20001"])
    client.force_login(alex)
    resp = client.post(reverse("syllabrary:start"), {"sections": [math.pk], "start_from": "previous"}, follow=True)
    assert Syllabus.objects.get(course=math.course).copied_from is None
    assert "no earlier MATH 1111 syllabus" in resp.content.decode()


def test_cannot_copy_someone_elses_syllabus(client, alex, math):  # noqa: F811
    from django.contrib.auth import get_user_model

    engl = _start(client, alex, ["20001"])
    other = get_user_model().objects.create_user("sam", password="pw-for-tests-only")
    other_engl = Syllabus.objects.create(
        course=engl.course, term=engl.term, template=engl.template, owner=other, content={"attendance": "Sam's"}
    )
    client.force_login(alex)
    resp = client.post(reverse("syllabrary:start"), {"sections": [math.pk], "start_from": str(other_engl.uuid)})
    assert resp.status_code == 400
    assert not Syllabus.objects.filter(course=math.course).exists()
