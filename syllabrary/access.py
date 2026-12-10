"""Who may work on which syllabus.

Every rule about editing, publishing, approving and sharing lives here, so
views, the LMS pages and the compliance dashboard agree.

- **Owner**: the person a syllabus belongs to, normally its instructor of record.
- **Instructor of record**: anyone the schedule lists on a section the syllabus
  covers, once their sign-in is linked to their instructor record. Co-instructors
  of team-taught sections, and a new instructor after the schedule changes, can
  edit and publish without being given anything.
- **Access grant** (:class:`~syllabrary.models.AccessGrant`): given by an
  administrator, or by an instructor for their own syllabus. One syllabus, a
  department, or a college or school; "edit drafts" or "edit and publish"; with
  an optional end date.
- **Administrators** (staff) can do everything.

Being a department chair (for the compliance dashboard) gives no editing
rights on its own; give the chair a department grant for that.
"""

from __future__ import annotations

from django.db.models import Q, QuerySet

from . import audit
from .departments import DepartmentMap
from .models import AccessGrant, Department, Section, SiteSettings, Syllabus


def _signed_in(user) -> bool:
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "is_active", False))


# --- Department and college grants -------------------------------------------------


def area_grants(user, level: str | None = None) -> QuerySet[AccessGrant]:
    grants = AccessGrant.active_for(user).filter(syllabus__isnull=True)
    if level:
        grants = grants.filter(level=level)
    return grants.select_related("department", "college")


def area_departments(user, level: str | None = None) -> list[Department]:
    """Departments the user has a department or college grant for."""
    found: dict[int, Department] = {}
    for g in area_grants(user, level):
        if g.department_id:
            found[g.department_id] = g.department
        elif g.college_id:
            for d in Department.objects.filter(college_id=g.college_id, active=True):
                found[d.pk] = d
    return sorted((d for d in found.values() if d.active), key=lambda d: d.name)


def area_subjects(user, level: str | None = None) -> set[str]:
    """Subject prefixes listed in the user's granted departments (for display; use area_q or in_area to decide)."""
    if not _signed_in(user):
        return set()
    return {s for d in area_departments(user, level) for s in d.subject_list()}


def area_q(user, level: str | None = None, prefix: str = "course__", dmap=None) -> Q:
    """A filter for everything in the user's granted departments, following the department mapping."""
    if not _signed_in(user):
        return Q(pk__in=[])
    ids = [d.pk for d in area_departments(user, level)]
    if not ids:
        return Q(pk__in=[])
    return (dmap or DepartmentMap()).q(ids, prefix)


def in_area(user, course, level: str | None = None, dmap=None) -> bool:
    """Whether the course is in one of the user's granted departments."""
    if not _signed_in(user):
        return False
    ids = {d.pk for d in area_departments(user, level)}
    return bool(ids) and bool(ids & (dmap or DepartmentMap()).department_ids(course.subject, course.number))


# --- One syllabus -----------------------------------------------------------------------


def is_instructor_of_record(user, syllabus: Syllabus) -> bool:
    return _signed_in(user) and syllabus.sections.filter(instructors__user=user).exists()


def _syllabus_grant(user, syllabus: Syllabus) -> AccessGrant | None:
    if not _signed_in(user) or syllabus.pk is None:
        return None
    grants = list(AccessGrant.active_for(user).filter(syllabus=syllabus))
    return max(grants, key=lambda g: g.level == AccessGrant.Level.PUBLISH, default=None)


def _is_teacher(user, syllabus: Syllabus) -> bool:
    return syllabus.owner_id == user.pk or is_instructor_of_record(user, syllabus)


def can_edit(user, syllabus: Syllabus) -> bool:
    if not _signed_in(user):
        return False
    if user.is_staff or _is_teacher(user, syllabus) or _syllabus_grant(user, syllabus):
        return True
    return in_area(user, syllabus.course)


def can_approve(user, syllabus: Syllabus) -> bool:
    """Publish without review, and approve syllabi that wait for review."""
    if not _signed_in(user):
        return False
    return user.is_staff or in_area(user, syllabus.course, AccessGrant.Level.PUBLISH)


def can_publish(user, syllabus: Syllabus) -> bool:
    """Publish, or submit for review when the site requires review. Also: delete a draft, discard changes."""
    if not _signed_in(user):
        return False
    if user.is_staff or _is_teacher(user, syllabus):
        return True
    grant = _syllabus_grant(user, syllabus)
    if grant and grant.level == AccessGrant.Level.PUBLISH:
        return True
    return can_approve(user, syllabus)


def can_share(user, syllabus: Syllabus) -> bool:
    """Give other people access to this one syllabus."""
    if not _signed_in(user):
        return False
    if user.is_staff:
        return True
    return SiteSettings.load().faculty_can_share and _is_teacher(user, syllabus)


# --- Lists ------------------------------------------------------------------------------


def my_syllabi(user) -> QuerySet[Syllabus]:
    """What "My syllabi" lists: syllabi the user owns, teaches, or was given one by one.

    Department and college grants are left out here (they can cover hundreds);
    those syllabi are reached from the compliance dashboard.
    """
    if not _signed_in(user):
        return Syllabus.objects.none()
    granted = AccessGrant.active_for(user).filter(syllabus__isnull=False).values("syllabus_id")
    return Syllabus.objects.filter(Q(owner=user) | Q(sections__instructors__user=user) | Q(pk__in=granted)).distinct()


def editable_syllabi(user) -> QuerySet[Syllabus]:
    """Every syllabus the user can edit."""
    if not _signed_in(user):
        return Syllabus.objects.none()
    if user.is_staff:
        return Syllabus.objects.all()
    return Syllabus.objects.filter(Q(pk__in=my_syllabi(user).values("pk")) | area_q(user)).distinct()


def startable_sections(user) -> QuerySet[Section]:
    """Sections the user may start a syllabus for (covered or not)."""
    if not _signed_in(user):
        return Section.objects.none()
    if user.is_staff:
        return Section.objects.all()
    return Section.objects.filter(Q(instructors__user=user) | area_q(user)).distinct()


def can_start(user, section: Section) -> bool:
    return startable_sections(user).filter(pk=section.pk).exists()


# --- Ownership -----------------------------------------------------------------------


def _teachers(sections) -> list:
    """Active login accounts of the sections' instructors of record, in a stable order."""
    users = []
    for section in sections:
        for inst in section.instructors.select_related("user").order_by("name", "pk"):
            if inst.user_id and inst.user.is_active and inst.user not in users:
                users.append(inst.user)
    return users


def owner_for(sections, starter):
    """Who a new syllabus belongs to: the person starting it if they teach it,
    else the first instructor of record with a login, else the person starting it."""
    teachers = _teachers(sections)
    if starter in teachers or not teachers:
        return starter
    return teachers[0]


def change_owner(syllabus: Syllabus, new_owner, reason: str, request=None) -> bool:
    """Give a syllabus to someone else, and record it. Returns False if nothing changed."""
    if new_owner is None or syllabus.owner_id == new_owner.pk:
        return False
    old = syllabus.owner
    syllabus.owner = new_owner
    syllabus.save(update_fields=["owner", "updated"])
    audit.record(
        "syllabus.owner_changed",
        request,
        obj=syllabus,
        old_owner=old.get_username(),
        new_owner=new_owner.get_username(),
        reason=reason,
    )
    return True


def follow_instructor_of_record(syllabus: Syllabus, request=None, reason: str = "") -> bool:
    """If the owner no longer teaches any covered section, give the syllabus to
    an instructor of record who has a login. Leaves it alone otherwise."""
    teachers = _teachers(syllabus.sections.all())
    if not teachers or syllabus.owner in teachers:
        return False
    return change_owner(
        syllabus, teachers[0], reason or "the instructor of record changed in the class schedule", request
    )
