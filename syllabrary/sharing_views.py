"""Giving other people access to syllabi, and moving syllabi between people.

Every grant, change and removal is recorded in the audit trail by the
AccessGrant signals in audit.py; ownership changes by access.change_owner.
"""

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from . import access
from .departments import DepartmentMap
from .forms import ReassignForm, ShareForm
from .models import AccessGrant, Instructor, Syllabus, Term, term_order
from .views import _editable


def _people(syllabus: Syllabus) -> dict:
    """Everyone who can work on a syllabus, and why, for the Sharing page."""
    teachers = list(Instructor.objects.filter(sections__in=syllabus.sections.all()).select_related("user").distinct())
    grants = list(AccessGrant.objects.filter(syllabus=syllabus).select_related("user", "granted_by"))
    area = list(
        AccessGrant.objects.filter(syllabus__isnull=True)
        .filter(user__is_active=True)
        .select_related("user", "department", "college")
        .order_by("user__username")
    )
    dmap = DepartmentMap()
    departments = dmap.department_ids(syllabus.course.subject, syllabus.course.number)
    colleges = dmap.college_ids(syllabus.course.subject, syllabus.course.number)
    area = [
        g
        for g in area
        if g.active and ((g.department_id in departments) or (g.college_id and g.college_id in colleges))
    ]
    return {"teachers": teachers, "grants": grants, "area_grants": area}


@login_required
def sharing(request, uuid):
    """Who can work on this syllabus; the owner (or an admin) can add and remove people."""
    syllabus = _editable(request, uuid)
    may_share = access.can_share(request.user, syllabus)
    form = ShareForm(request.POST or None)
    if request.method == "POST":
        if not may_share:
            messages.error(request, "Only the instructor of record or an administrator can share this syllabus.")
            return redirect("syllabrary:sharing", uuid=uuid)
        if request.POST.get("action") == "remove":
            grant = AccessGrant.objects.filter(syllabus=syllabus, pk=request.POST.get("grant", "")).first()
            if grant:
                name = grant.user.get_full_name() or grant.user.get_username()
                grant.delete()
                messages.success(request, f"{name} no longer has access to this syllabus.")
            return redirect("syllabrary:sharing", uuid=uuid)
        if form.is_valid():
            person = form.cleaned_data["person"]
            name = person.get_full_name() or person.get_username()
            if person.is_staff or access.is_instructor_of_record(person, syllabus) or person == syllabus.owner:
                messages.info(request, f"{name} can already edit this syllabus.")
                return redirect("syllabrary:sharing", uuid=uuid)
            grant = AccessGrant.objects.filter(syllabus=syllabus, user=person).first()
            grant = grant or AccessGrant(syllabus=syllabus, user=person, granted_by=request.user)
            changed = grant.pk is not None
            grant.level = form.cleaned_data["level"]
            grant.expires = form.cleaned_data["expires"]
            grant.note = form.cleaned_data["note"]
            grant.save()
            what = "can now edit and publish" if grant.level == AccessGrant.Level.PUBLISH else "can now edit"
            ends = f" until {date_format(grant.expires, 'F j, Y')}" if grant.expires else ""
            messages.success(
                request,
                f"{'Updated: ' if changed else ''}{name} {what} this syllabus{ends}. It appears in their My syllabi.",
            )
            return redirect("syllabrary:sharing", uuid=uuid)
    return render(
        request,
        "syllabrary/sharing.html",
        {"syllabus": syllabus, "form": form, "may_share": may_share, **_people(syllabus)},
        status=400 if form.errors else 200,
    )


# --- Administrators: move syllabi between people ------------------------------------------


@staff_member_required
def reassign(request):
    """Move every syllabus (or one term's) from one person to another.

    The first submit shows what would move; ticking the box and submitting
    again moves them. Each move is recorded in the audit trail.
    """
    form = ReassignForm(request.POST or None)
    preview = None
    if request.method == "POST" and form.is_valid():
        source, target, term = (form.cleaned_data[k] for k in ("from_person", "to_person", "term"))
        qs = Syllabus.objects.filter(owner=source).select_related("course", "term").order_by(*term_order("term"))
        if term:
            qs = qs.filter(term=term)
        preview = list(qs)
        if preview and request.POST.get("confirm"):
            reason = f"reassigned by an administrator from {source.get_username()} to {target.get_username()}"
            moved = sum(access.change_owner(s, target, reason, request) for s in preview)
            messages.success(
                request,
                f"Moved {moved} syllabus{'' if moved == 1 else 'es'} to {target.get_full_name() or target}. "
                "Published versions keep their history.",
            )
            return redirect("syllabrary:reassign")
        if not preview:
            messages.info(request, "That person owns no syllabi" + (f" for {term.name}." if term else "."))
    return render(request, "syllabrary/reassign.html", {"form": form, "preview": preview, "terms": Term.objects.all()})


@staff_member_required
@require_POST
def follow_instructors(request):
    """Give every syllabus whose owner no longer teaches it to its instructor of record."""
    term = request.POST.get("term", "")
    qs = Syllabus.objects.prefetch_related("sections__instructors__user").select_related("owner")
    if term:
        qs = qs.filter(term__code=term)
    moved = sum(access.follow_instructor_of_record(s, request, "matched to the instructor of record") for s in qs)
    messages.success(request, f"Gave {moved} syllabus{'' if moved == 1 else 'es'} to their instructor of record.")
    return redirect("syllabrary:reassign")
