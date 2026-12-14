import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary.models import Instructor, Section, SiteSettings, Syllabus, SyllabusTemplate
from syllabrary.sync import sync
from tests.test_sis import SAMPLE


@pytest.fixture
def setup(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("alex", password="pw-for-tests-only")
    inst = Instructor.objects.get(external_id="900000001")
    inst.user = user
    inst.save()
    return user


def _start(client, user, crns):
    client.force_login(user)
    ids = [Section.objects.get(crn=c).pk for c in crns]
    return client.post(reverse("syllabrary:start"), {"sections": ids})


def test_instructor_sees_only_own_sections(client, setup):
    client.force_login(setup)
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "ENGL 1101" in html and "MATH 1111" not in html


def test_one_syllabus_covers_identical_sections_and_prefills(client, setup):
    resp = _start(client, setup, ["20001", "20002"])
    s = Syllabus.objects.get()
    assert resp.url == reverse("syllabrary:edit_step", args=[s.uuid, 1])
    assert s.sections.count() == 2
    assert s.content["description"].startswith("A composition course")


def test_cannot_mix_courses(client, setup):
    setup.is_staff = True
    setup.save()
    resp = _start(client, setup, ["20001", "20010"])
    assert resp.status_code == 400
    assert not Syllabus.objects.exists()


def test_full_flow_publishes_and_appears_publicly(client, setup):
    _start(client, setup, ["20001"])
    s = Syllabus.objects.get()
    steps = list(s.template.sections.all())

    # Submitting with required sections empty is refused.
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.DRAFT

    for n, sec in enumerate(steps, start=1):
        if sec.required:
            client.post(
                reverse("syllabrary:edit_step", args=[s.uuid, n]),
                {"answer": f"Answer for {sec.title}", "action": "next"},
            )
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.PUBLISHED

    client.logout()
    assert "ENGL 1101" in client.get(reverse("syllabrary:browse")).content.decode()
    detail = client.get(s.get_absolute_url()).content.decode()
    assert "Answer for Course schedule" in detail
    assert "alex.example@example.edu" not in detail  # no instructor contact details publicly


def test_review_mode_holds_submission(client, setup):
    site = SiteSettings.load()
    site.require_review = True
    site.save()
    _start(client, setup, ["20001"])
    s = Syllabus.objects.get()
    for n, _sec in enumerate(s.template.sections.all(), start=1):
        client.post(reverse("syllabrary:edit_step", args=[s.uuid, n]), {"answer": "x", "action": "next"})
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.SUBMITTED


def test_drafts_are_private(client, setup):
    _start(client, setup, ["20001"])
    s = Syllabus.objects.get()
    client.logout()
    assert client.get(s.get_absolute_url()).status_code == 404
    other = get_user_model().objects.create_user("other", password="pw-for-tests-only")
    client.force_login(other)
    assert client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).status_code == 404


def test_shared_instructor_listed_once(client, setup):
    _start(client, setup, ["20001", "20002"])  # same instructor teaches both sections
    s = Syllabus.objects.get()
    s.publish()
    client.logout()
    html = client.get(reverse("syllabrary:browse")).content.decode()
    assert html.count("Alex Example") == 1
    assert "1 syllabus found" in html


def test_covered_sections_not_offered_again(client, setup):
    _start(client, setup, ["20001"])
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "CRN 20001" not in html.split("Start a syllabus")[1]
    assert "CRN 20002" in html


@pytest.mark.parametrize(
    "q,found",
    [
        ("ENGL", True),
        ("engl 1101", True),
        ("ENGL1101", True),
        ("1101", True),
        ("English Composition", True),
        ("Alex Example", True),
        ("20001", True),
        ("MATH", False),
        ("ENGL 1111", False),
        ("MATH 1101", False),
    ],
)
def test_browse_search_by_subject_and_number(client, setup, q, found):
    s = Syllabus.objects.create(
        course=Section.objects.get(crn="20001").course,
        term=Section.objects.get(crn="20001").term,
        owner=setup,
        status=Syllabus.Status.PUBLISHED,
        template=SyllabusTemplate.objects.first(),
    )
    s.sections.add(Section.objects.get(crn="20001"))
    html = client.get(reverse("syllabrary:browse"), {"q": q}).content.decode()
    assert ("1 syllabus found" in html) is found


def test_section_links_and_lms_howto_on_faculty_pages(client, setup):
    _start(client, setup, ["20001", "20002"])
    s = Syllabus.objects.get()
    links = [reverse("syllabrary:section_link", args=["202702", c]) for c in ("20001", "20002")]
    for url in (reverse("syllabrary:my_syllabi"), reverse("syllabrary:review", args=[s.uuid])):
        html = client.get(url).content.decode()
        assert "Add to your LMS course" in html
        assert all(f"http://testserver{link}" in html for link in links)
        assert html.count('data-copy="link-') == 2
        assert 'id="lms-howto"' in html and "Create a Link" in html and "Open as External Resource" in html
        assert "copy-links.js" in html
    # The explanation is given once on My syllabi, and in full on the review page.
    my = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert my.count("always opens the latest published version") == 1
    review = client.get(reverse("syllabrary:review", args=[s.uuid])).content.decode()
    assert "it says the syllabus is not posted yet" in review  # still a draft
