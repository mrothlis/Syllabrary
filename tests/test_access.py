"""Access for people other than a syllabus's owner: co-instructors, shared
syllabi, department editors, approvers, reassignment, and the audit trail."""

import datetime

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse
from django.utils import timezone

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary import access
from syllabrary.models import (
    AccessGrant,
    AuditEvent,
    College,
    Department,
    Instructor,
    Section,
    SiteSettings,
    Syllabus,
)
from syllabrary.sync import sync
from tests.test_rich_templates import SAMPLE, _start, alex  # noqa: F401  (fixtures)

User = get_user_model()


def _user(name, **kw):
    return User.objects.create_user(name, email=f"{name}@example.edu", password="pw-for-tests-only", **kw)


@pytest.fixture
def team(alex):  # noqa: F811
    """MATH 1111-W1 (CRN 20011) is team-taught by Sam and Jordan; both can sign in."""
    sam, jordan = _user("sam"), _user("jordan")
    Instructor.objects.filter(external_id="900000002").update(user=sam)
    Instructor.objects.filter(external_id="900000003").update(user=jordan)
    return sam, jordan


def _fill_required(s):
    for section in s.template.sections.all():
        if section.required and not section.locked:
            s.content[section.key] = "<p>Filled</p>"
    s.save()


def _events(name):
    return list(AuditEvent.objects.filter(event=name).order_by("id"))


# --- Co-instructors and the instructor of record ----------------------------------------


def test_co_instructor_can_edit_and_publish_a_team_taught_syllabus(client, team):
    sam, jordan = team
    s = _start(client, sam, ["20011"])
    assert s.owner == sam
    _fill_required(s)
    client.force_login(jordan)
    assert client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).status_code == 200
    page = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "You teach this too. Owner: sam" in page
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.PUBLISHED
    assert access.can_share(jordan, s)


def test_someone_else_cannot_see_or_edit(client, team, alex):  # noqa: F811
    sam, _ = team
    s = _start(client, sam, ["20011"])
    client.force_login(alex)
    assert client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).status_code == 404
    assert client.get(reverse("syllabrary:sharing", args=[s.uuid])).status_code == 404
    assert client.get(s.get_absolute_url()).status_code == 404
    assert not access.can_edit(AnonymousUser(), s)


def test_sync_moves_ownership_to_the_new_instructor_of_record(client, alex, tmp_path):  # noqa: F811
    s = _start(client, alex, ["20001"])
    newbie = _user("riley")
    Instructor.objects.create(external_id="900000099", name="Riley New", user=newbie)
    (tmp_path / "terms.csv").write_text((SAMPLE / "terms.csv").read_text())
    rows = (SAMPLE / "sections.csv").read_text().splitlines()
    rows = [r.replace("900000001,Alex Example", "900000099,Riley New") if ",20001," in r else r for r in rows]
    (tmp_path / "sections.csv").write_text("\n".join(rows) + "\n")
    result = sync(CSVAdapter(directory=tmp_path))
    s.refresh_from_db()
    assert result.reassigned == 1 and s.owner == newbie
    event = _events("syllabus.owner_changed")[-1]
    assert event.details["old_owner"] == "alex" and event.details["new_owner"] == "riley"
    assert not access.can_edit(alex, s)


def test_ownership_stays_when_the_new_instructor_cannot_sign_in(client, alex):  # noqa: F811
    s = _start(client, alex, ["20001"])
    section = Section.objects.get(crn="20001")
    section.instructors.set([Instructor.objects.create(external_id="x1", name="No Login")])
    assert access.follow_instructor_of_record(s) is False
    assert Syllabus.objects.get(pk=s.pk).owner == alex


# --- Sharing one syllabus ----------------------------------------------------------------


def test_owner_shares_with_a_ta_who_can_edit_but_not_publish(client, alex):  # noqa: F811
    s = _start(client, alex, ["20001"])
    _fill_required(s)
    ta = _user("ta")
    url = reverse("syllabrary:sharing", args=[s.uuid])
    page = client.get(url).content.decode()
    assert "Share with someone" in page and "the owner: edit and publish" in page
    resp = client.post(url, {"action": "add", "person": "TA@example.edu", "level": "edit", "note": "TA"})
    assert resp.status_code == 302
    grant = AccessGrant.objects.get(syllabus=s, user=ta)
    assert grant.granted_by == alex and grant.level == "edit"
    event = _events("access.granted")[-1]
    assert event.username == "alex" and event.details["person"] == "ta" and event.details["level"] == "edit"

    client.force_login(ta)
    my = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "Shared with you (edit drafts). Owner: alex" in my
    assert reverse("syllabrary:discard", args=[s.uuid]) not in my
    review = client.get(reverse("syllabrary:review", args=[s.uuid])).content.decode()
    assert "publishing it is up to" in review and 'type="submit" class="button"' not in review
    assert client.post(reverse("syllabrary:review", args=[s.uuid])).status_code == 403
    assert client.post(reverse("syllabrary:discard", args=[s.uuid]), {"confirm": "1"}).status_code == 403
    # Editing works.
    assert client.post(reverse("syllabrary:edit_step", args=[s.uuid, 1]), {"action": "save"}).status_code == 302
    # A TA can't share further.
    assert client.post(url, {"action": "add", "person": "alex", "level": "edit"}).status_code == 302
    assert AccessGrant.objects.count() == 1


def test_share_level_change_expiry_and_removal_are_audited(client, alex):  # noqa: F811
    s = _start(client, alex, ["20001"])
    co = _user("co")
    url = reverse("syllabrary:sharing", args=[s.uuid])
    client.post(url, {"action": "add", "person": "co", "level": "edit"})
    later = timezone.localdate() + datetime.timedelta(days=30)
    client.post(url, {"action": "add", "person": "co", "level": "publish", "expires": later.isoformat()})
    grant = AccessGrant.objects.get(user=co)
    assert grant.level == "publish" and grant.expires == later
    assert _events("access.changed")[-1].details["ends"] == later.isoformat()
    assert access.can_publish(co, s)
    client.post(url, {"action": "remove", "grant": grant.pk})
    assert not AccessGrant.objects.exists()
    assert _events("access.removed")[-1].details["person"] == "co"
    assert not access.can_edit(co, s)


def test_expired_grant_gives_no_access(client, alex):  # noqa: F811
    s = _start(client, alex, ["20001"])
    old = _user("old")
    AccessGrant.objects.create(user=old, syllabus=s, expires=timezone.localdate() - datetime.timedelta(days=1))
    assert not access.can_edit(old, s)
    client.force_login(old)
    assert client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).status_code == 404


def test_share_form_errors(client, alex):  # noqa: F811
    s = _start(client, alex, ["20001"])
    url = reverse("syllabrary:sharing", args=[s.uuid])
    resp = client.post(url, {"action": "add", "person": "nobody@example.edu", "level": "edit"})
    assert resp.status_code == 400 and "can sign in to Syllabrary yet" in resp.content.decode()
    _user("x")
    past = (timezone.localdate() - datetime.timedelta(days=2)).isoformat()
    resp = client.post(url, {"action": "add", "person": "x", "level": "edit", "expires": past})
    assert resp.status_code == 400 and "Pick today or a later day" in resp.content.decode()
    resp = client.post(url, {"action": "add", "person": "alex", "level": "edit"}, follow=True)
    assert "can already edit" in resp.content.decode()


def test_faculty_sharing_can_be_turned_off(client, alex):  # noqa: F811
    s = _start(client, alex, ["20001"])
    site = SiteSettings.load()
    site.faculty_can_share = False
    site.save()
    page = client.get(reverse("syllabrary:sharing", args=[s.uuid])).content.decode()
    assert "Only the instructor of record or an administrator" in page
    _user("ta")
    client.post(reverse("syllabrary:sharing", args=[s.uuid]), {"action": "add", "person": "ta", "level": "edit"})
    assert not AccessGrant.objects.exists()
    staff = _user("boss", is_staff=True)
    assert access.can_share(staff, s)


# --- Department and college editors -----------------------------------------------------------


@pytest.fixture
def english(alex):  # noqa: F811
    college = College.objects.create(name="College of Letters")
    return Department.objects.create(name="English", subjects="ENGL", college=college)


def test_department_editor_starts_a_syllabus_for_the_instructor(client, english):
    helper = _user("helper")
    AccessGrant.objects.create(user=helper, department=english)
    client.force_login(helper)
    nav = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "Open the syllabus dashboard" in nav and reverse("syllabrary:compliance") in nav
    dash = client.get(reverse("syllabrary:compliance"), {"term": "202702"})
    assert dash.status_code == 200
    html = dash.content.decode()
    section = Section.objects.get(crn="20002")
    assert f"?section={section.pk}#start-heading" in html and "MATH" not in html
    page = client.get(reverse("syllabrary:my_syllabi"), {"section": section.pk})
    assert page.context["requested"] == section
    assert page.context["form"].initial["sections"] == [section.pk]
    resp = client.post(reverse("syllabrary:start") + f"?section={section.pk}", {"sections": [section.pk]}, follow=True)
    s = Syllabus.objects.get(sections=section)
    assert s.owner.username == "alex"  # the instructor of record owns it
    assert "belongs to alex, the instructor of record" in resp.content.decode()
    assert _events("syllabus.created")[-1].username == "helper"
    assert access.can_edit(helper, s) and access.can_publish(helper, s) is False
    # Not MATH.
    math = Section.objects.get(crn="20010")
    assert not access.can_start(helper, math)
    resp = client.post(reverse("syllabrary:start"), {"sections": [math.pk]})
    assert resp.status_code == 400


def test_college_grant_with_publish_approves_waiting_syllabi(client, english):
    site = SiteSettings.load()
    site.require_review = True
    site.save()
    owner = User.objects.get(username="alex")
    s = _start(client, owner, ["20001"])
    _fill_required(s)
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.SUBMITTED
    dean = _user("dean")
    AccessGrant.objects.create(user=dean, college=english.college, level=AccessGrant.Level.PUBLISH)
    assert access.area_subjects(dean) == {"ENGL"}
    client.force_login(dean)
    dash = client.get(reverse("syllabrary:compliance"), {"term": "202702"}).content.decode()
    assert reverse("syllabrary:review", args=[s.uuid]) in dash
    page = client.get(reverse("syllabrary:review", args=[s.uuid])).content.decode()
    assert "publishes directly without waiting for review" in page
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.PUBLISHED
    assert s.versions.get().published_by == dean


def test_chair_alone_cannot_edit(client, english):
    chair = _user("chair")
    english.chairs.add(chair)
    owner = User.objects.get(username="alex")
    s = _start(client, owner, ["20001"])
    assert not access.can_edit(chair, s)
    client.force_login(chair)
    html = client.get(reverse("syllabrary:compliance"), {"term": "202702"}).content.decode()
    assert "Actions" not in html


# --- Administrators -----------------------------------------------------------------------------


def test_reassign_page_previews_then_moves_and_audits(client, alex):  # noqa: F811
    s1 = _start(client, alex, ["20001"])
    s2 = _start(client, alex, ["30001"])
    admin = _user("admin", is_staff=True)
    alex.is_active = False  # left the institution
    alex.save()
    taker = _user("taker")
    client.force_login(admin)
    url = reverse("syllabrary:reassign")
    assert client.get(url).status_code == 200
    resp = client.post(url, {"from_person": "alex", "to_person": "taker", "term": s1.term.pk})
    assert resp.status_code == 200 and resp.context["preview"] == [s1]
    client.post(url, {"from_person": "alex", "to_person": "taker", "term": s1.term.pk, "confirm": "1"})
    s1.refresh_from_db()
    s2.refresh_from_db()
    assert s1.owner == taker and s2.owner == alex
    assert _events("syllabus.owner_changed")[-1].username == "admin"
    resp = client.post(url, {"from_person": "taker", "to_person": "taker"})
    assert "Pick two different people" in resp.content.decode()
    resp = client.post(url, {"from_person": "nobody", "to_person": "taker"})
    assert "No account has" in resp.content.decode()
    resp = client.post(url, {"from_person": "admin", "to_person": "taker"}, follow=True)
    assert "owns no syllabi" in resp.content.decode()


def test_match_owners_button(client, team):
    sam, jordan = team
    admin = _user("admin", is_staff=True)
    client.force_login(admin)
    s = _start(client, admin, ["20011"])
    assert s.owner == jordan  # started by an admin: the first instructor of record (by name) owns it
    s.owner = admin
    s.save()
    client.force_login(admin)
    resp = client.post(reverse("syllabrary:follow_instructors"), {"term": "202702"}, follow=True)
    assert "Gave 1 syllabus to" in resp.content.decode()
    assert Syllabus.objects.get(pk=s.pk).owner == jordan
    assert access.owner_for(list(s.sections.all()), sam) == sam  # a teacher who starts it keeps it


def test_admin_grant_pages_and_actions(client, english):
    admin = User.objects.create_superuser("root", "root@example.edu", "pw-for-tests-only")
    helper = _user("helper")
    client.force_login(admin)
    resp = client.post(
        reverse("admin:syllabrary_accessgrant_add"),
        {"user": helper.pk, "department": english.pk, "level": "edit", "note": "assistant"},
    )
    assert resp.status_code == 302, resp.content.decode()[:2000]
    grant = AccessGrant.objects.get()
    assert grant.granted_by == admin and "all of English" in str(grant)
    assert _events("access.granted")[-1].details["scope"] == "all of English"
    assert client.get(reverse("admin:syllabrary_accessgrant_changelist")).status_code == 200
    # Exactly one scope.
    resp = client.post(reverse("admin:syllabrary_accessgrant_add"), {"user": helper.pk, "level": "edit"})
    assert "Choose exactly one" in resp.content.decode()
    # The department page lists its editors inline.
    assert (
        "Department editors"
        in client.get(reverse("admin:syllabrary_department_change", args=[english.pk])).content.decode()
    )
    assert client.get(reverse("admin:syllabrary_college_change", args=[english.college.pk])).status_code == 200


def test_admin_owner_change_and_give_to_instructor_action(client, team):
    sam, jordan = team
    admin = User.objects.create_superuser("root", "root@example.edu", "pw-for-tests-only")
    s = _start(client, sam, ["20011"])
    client.force_login(admin)
    change = reverse("admin:syllabrary_syllabus_change", args=[s.pk])
    page = client.get(change)
    assert "Shared with" in page.content.decode()
    form = page.context["adminform"].form
    data = {k: v for k, v in form.initial.items() if v is not None and k not in ("sections",)}
    data.update(
        {
            "owner": admin.pk,
            "sections": [x.pk for x in s.sections.all()],
            "course": s.course_id,
            "term": s.term_id,
            "template": s.template_id,
            "status": s.status,
            "content": "{}",
            "access_grants-TOTAL_FORMS": "1",
            "access_grants-INITIAL_FORMS": "0",
            "access_grants-0-user": jordan.pk,
            "access_grants-0-level": "edit",
            "versions-TOTAL_FORMS": "0",
            "versions-INITIAL_FORMS": "0",
        }
    )
    resp = client.post(change, data)
    assert resp.status_code == 302, resp.content.decode()[:3000]
    s.refresh_from_db()
    assert s.owner == admin
    assert _events("syllabus.owner_changed")[-1].details["reason"].startswith("changed by an administrator")
    assert AccessGrant.objects.get(syllabus=s).granted_by == admin
    client.post(
        reverse("admin:syllabrary_syllabus_changelist"),
        {"action": "give_to_instructor", "_selected_action": [s.pk]},
    )
    assert Syllabus.objects.get(pk=s.pk).owner == jordan


def test_deleting_a_syllabus_removes_its_grants_and_records_it(client, alex):  # noqa: F811
    s = _start(client, alex, ["20001"])
    AccessGrant.objects.create(user=_user("ta"), syllabus=s)
    client.post(reverse("syllabrary:discard", args=[s.uuid]), {"confirm": "1"})
    assert not AccessGrant.objects.exists()
    assert _events("access.removed")


def test_lms_teacher_sections_include_department_grants(client, team, english):
    from integrations.lms.views import _teacher_sections

    sam, jordan = team
    assert set(_teacher_sections(jordan).values_list("crn", flat=True)) == {"20011"}
    AccessGrant.objects.create(user=jordan, department=english)
    assert set(_teacher_sections(jordan).values_list("crn", flat=True)) == {"20011", "20001", "20002", "30001"}
    assert not _teacher_sections(None).exists()
