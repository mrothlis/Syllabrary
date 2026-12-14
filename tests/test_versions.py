"""Published versions: edits go up as new versions and earlier ones stay public as an archive."""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary import versions
from syllabrary.models import (
    Instructor,
    Section,
    SharedSection,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
    SyllabusVersion,
)
from syllabrary.sync import sync
from syllabrary.versions import SHARED_TEXT_NOTE, compare
from tests.test_sis import SAMPLE

FULL = {
    "instructor_info": "<p>Office hours: Tuesdays 2-4 pm.</p>",
    "description": "<p>A composition course.</p>",
    "learning_outcomes": "Write clearly\nRevise drafts",
    "required_materials": "None",
    "grading": "Essays: 60%\nFinal: 40%",
    "attendance": "<p>Attendance is taken daily.</p><p>The midterm is on March 5.</p>",
    "academic_integrity": "<p>Do your own work.</p>",
    "schedule": "<p>Week 1: Introductions.</p>",
}


@pytest.fixture
def alex(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("alex", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="900000001").update(user=user)
    return user


@pytest.fixture
def published(alex):
    s = Syllabus.objects.create(
        course=Section.objects.get(crn="20001").course,
        term=Section.objects.get(crn="20001").term,
        template=SyllabusTemplate.default(),
        owner=alex,
        content=dict(FULL),
    )
    s.sections.set([Section.objects.get(crn="20001")])
    s.publish()
    return s


def _edit(s, key, value):
    s.content[key] = value
    s.save(update_fields=["content"])


def test_first_publish_is_version_one(published):
    v = published.current_version()
    assert v.number == 1 and published.versions.count() == 1
    assert published.has_unpublished_changes() is False


def test_edits_stay_private_until_published_then_old_version_is_archived(client, published, alex):
    _edit(published, "attendance", "<p>Attendance is taken daily.</p><p>The midterm is on March 12.</p>")
    public = client.get(published.get_absolute_url()).content.decode()
    assert "March 5" in public and "March 12" not in public  # the working copy is not public yet

    client.force_login(alex)
    review = client.get(reverse("syllabrary:review", args=[published.uuid])).content.decode()
    assert "Changes from the published version (1)" in review and "Publish as version 2" in review
    client.post(reverse("syllabrary:review", args=[published.uuid]), {"change_note": "Snow closure."})
    client.logout()

    assert published.versions.count() == 2
    current = client.get(published.get_absolute_url()).content.decode()
    assert "March 12" in current and "March 5" not in current
    assert reverse("syllabrary:versions", args=[published.uuid]) in current

    history = client.get(reverse("syllabrary:versions", args=[published.uuid])).content.decode()
    assert "Snow closure." in history
    assert "Removed: </span>The midterm is on March 5." in history
    assert "Added: </span>The midterm is on March 12." in history

    old = client.get(reverse("syllabrary:version", args=[published.uuid, 1])).content.decode()
    assert "March 5" in old and "kept as an archive and is not the current syllabus" in old
    assert client.get(reverse("syllabrary:version", args=[published.uuid, 3])).status_code == 404


def test_publishing_without_changes_makes_no_version(client, published, alex):
    client.force_login(alex)
    client.post(reverse("syllabrary:review", args=[published.uuid]))
    assert published.versions.count() == 1


def test_with_review_required_current_version_stays_up_until_approved(client, published, alex, django_user_model):
    SiteSettings.objects.update_or_create(pk=1, defaults={"require_review": True})
    _edit(published, "grading", "Essays: 50%\nFinal: 50%")
    client.force_login(alex)
    client.post(reverse("syllabrary:review", args=[published.uuid]), {"change_note": "Rebalanced."})
    published.refresh_from_db()
    assert published.status == Syllabus.Status.PUBLISHED and published.revision_submitted_at
    assert published.versions.count() == 1
    client.logout()
    assert "Essays: 60%" in client.get(published.get_absolute_url()).content.decode()

    boss = django_user_model.objects.create_superuser("boss", "", "pw-for-tests-only")
    client.force_login(boss)
    client.post(
        reverse("admin:syllabrary_syllabus_changelist"),
        {
            "action": "publish_selected",
            "_selected_action": [published.pk],
        },
    )
    published.refresh_from_db()
    v = published.current_version()
    assert v.number == 2 and v.note == "Rebalanced." and v.published_by == boss
    assert published.revision_submitted_at is None and published.change_note == ""


def test_first_submission_waits_for_review_and_keeps_its_note(client, alex):
    SiteSettings.objects.update_or_create(pk=1, defaults={"require_review": True})
    s = Syllabus.objects.create(
        course=Section.objects.get(crn="20001").course,
        term=Section.objects.get(crn="20001").term,
        template=SyllabusTemplate.default(),
        owner=alex,
        content=dict(FULL),
    )
    client.force_login(alex)
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.SUBMITTED and not s.versions.exists()
    client.logout()
    assert client.get(reverse("syllabrary:versions", args=[s.uuid])).status_code == 404


def test_shared_text_change_makes_a_version_without_publishing_pending_edits(published):
    _edit(published, "attendance", "<p>Unreviewed draft text.</p>")
    SharedSection.objects.create(
        name="Integrity",
        section_key="academic_integrity",
        mode=SharedSection.Mode.LOCKED,
        text="<p>Institution integrity statement.</p>",
    )
    run = versions.pending_refresh()
    assert run is not None  # runs after commit
    run()
    published.refresh_from_db()
    v = published.current_version()
    assert v.number == 2 and v.note == SHARED_TEXT_NOTE
    text = str(v.blocks)
    assert "Institution integrity statement." in text and "Unreviewed draft text." not in text
    assert published.content["attendance"] == "<p>Unreviewed draft text.</p>"  # still the working copy
    assert published.has_unpublished_changes()


def test_hidden_sections_are_left_out_of_public_comparisons(published):
    published.template.sections.filter(key="grading").update(public=False)
    old = published.current_version().blocks
    new = published.snapshot({**published.content, "grading": "Essays: 10%"})
    for b in old + new:
        if b["key"] == "grading":
            b["public"] = False
    assert [c.title for c in compare(old, new)] == []
    assert [c.title for c in compare(old, new, include_private=True)] == ["Grading"]


def test_syllabus_published_before_versions_gets_version_one(client, published):
    SyllabusVersion.objects.all().delete()
    resp = client.get(published.get_absolute_url())
    assert resp.status_code == 200 and published.versions.get().number == 1


def test_unpublished_syllabus_has_no_public_versions(client, published):
    Syllabus.objects.filter(pk=published.pk).update(status=Syllabus.Status.DRAFT)
    assert client.get(reverse("syllabrary:versions", args=[published.uuid])).status_code == 404
    assert client.get(reverse("syllabrary:version", args=[published.uuid, 1])).status_code == 404


def test_compare_reports_lines_from_formatted_and_list_sections():
    old = [
        {
            "key": "a",
            "title": "A",
            "public": True,
            "parts": [{"source": None, "text": "<ul><li>One</li><li>Two</li></ul>", "formatted": True}],
        }
    ]
    new = [
        {
            "key": "a",
            "title": "A",
            "public": True,
            "parts": [{"source": None, "text": "<ul><li>One</li><li>Three</li></ul>", "formatted": True}],
        },
        {"key": "b", "title": "B", "public": True, "parts": [{"source": None, "text": "x\ny", "formatted": False}]},
    ]
    changes = compare(old, new)
    assert [(c.title, c.kind, c.lines) for c in changes] == [
        ("A", "changed", [("removed", "Two"), ("added", "Three")]),
        ("B", "added", [("added", "x"), ("added", "y")]),
    ]


# --- Deleting drafts and discarding changes -------------------------------------------


def test_instructor_can_delete_a_draft_and_start_again_as_a_copy(client, alex):
    s = Syllabus.objects.create(
        course=Section.objects.get(crn="20001").course,
        term=Section.objects.get(crn="20001").term,
        template=SyllabusTemplate.default(),
        owner=alex,
        content={"description": "<p>Oops</p>"},
    )
    s.sections.set([Section.objects.get(crn="20001")])
    client.force_login(alex)
    assert "Delete draft" in client.get(reverse("syllabrary:my_syllabi")).content.decode()
    page = client.get(reverse("syllabrary:discard", args=[s.uuid])).content.decode()
    assert "Delete this draft?" in page

    client.post(reverse("syllabrary:discard", args=[s.uuid]))  # not confirmed
    assert Syllabus.objects.filter(pk=s.pk).exists()
    client.post(reverse("syllabrary:discard", args=[s.uuid]), {"confirm": "1"})
    assert not Syllabus.objects.filter(pk=s.pk).exists()
    # The section is free to start again.
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "CRN 20001" in html


def test_discarding_changes_keeps_every_published_version(client, published, alex):
    SiteSettings.objects.update_or_create(pk=1, defaults={"require_review": True})
    _edit(published, "grading", "Essays: 10%")
    published.revision_submitted_at = published.updated
    published.change_note = "Draft note"
    published.save()
    client.force_login(alex)
    assert "Discard changes" in client.get(reverse("syllabrary:my_syllabi")).content.decode()
    client.post(reverse("syllabrary:discard", args=[published.uuid]), {"confirm": "1"})
    published.refresh_from_db()
    assert Syllabus.objects.filter(pk=published.pk).exists() and published.versions.count() == 1
    assert published.content["grading"] == FULL["grading"]
    assert published.revision_submitted_at is None and published.change_note == ""
    assert not published.has_unpublished_changes()


def test_published_syllabus_without_changes_cannot_be_deleted(client, published, alex):
    client.force_login(alex)
    resp = client.post(reverse("syllabrary:discard", args=[published.uuid]), {"confirm": "1"})
    assert resp.status_code == 302 and Syllabus.objects.filter(pk=published.pk).exists()
    assert published.versions.count() == 1


def test_others_cannot_delete_a_draft(client, published, django_user_model):
    Syllabus.objects.filter(pk=published.pk).update(status=Syllabus.Status.DRAFT)
    SyllabusVersion.objects.all().delete()
    client.force_login(django_user_model.objects.create_user("eve", password="pw-for-tests-only"))
    assert client.post(reverse("syllabrary:discard", args=[published.uuid]), {"confirm": "1"}).status_code == 404
    assert Syllabus.objects.filter(pk=published.pk).exists()


def test_admin_can_unpublish_and_republish_without_losing_versions(client, published, django_user_model):
    url = published.get_absolute_url()
    boss = django_user_model.objects.create_superuser("boss", "", "pw-for-tests-only")
    client.force_login(boss)
    client.post(
        reverse("admin:syllabrary_syllabus_changelist"),
        {
            "action": "unpublish_selected",
            "_selected_action": [published.pk],
        },
    )
    published.refresh_from_db()
    assert published.status == Syllabus.Status.DRAFT and published.versions.count() == 1
    client.logout()
    assert client.get(url).status_code == 404
    assert client.get(reverse("syllabrary:versions", args=[published.uuid])).status_code == 404

    client.force_login(boss)
    client.post(
        reverse("admin:syllabrary_syllabus_changelist"),
        {
            "action": "publish_selected",
            "_selected_action": [published.pk],
        },
    )
    published.refresh_from_db()
    assert published.status == Syllabus.Status.PUBLISHED and published.versions.count() == 1
    client.logout()
    assert client.get(url).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_refreshing_the_template_makes_one_version_not_one_per_section(published):
    # A real (autocommit) database: each save commits on its own unless the command groups them.
    from syllabrary.models import TemplateSection

    for key in ("description", "grading", "attendance"):
        TemplateSection.objects.filter(template=published.template, key=key).update(title=f"Old {key}")
    versions.republish_for_shared_text()  # published under the old titles
    assert published.versions.count() == 2
    call_command("load_starter_template")  # keeps admin edits: nothing changes
    assert published.versions.count() == 2
    call_command("load_starter_template", "--reset")
    published.refresh_from_db()
    assert published.versions.count() == 3
    assert published.current_version().note == SHARED_TEXT_NOTE
