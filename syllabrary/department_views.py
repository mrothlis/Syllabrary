"""The Departments page: administrators see and change which department each subject and course belongs to.

The rules live in departments.py; these views only read the forms and say what happened.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from integrations.departments.base import field_map
from integrations.departments.registry import configured

from . import departments
from .departments import MappingError
from .models import College, CourseDepartment, Department, DepartmentRefresh

MAX_UPLOAD = 5 * 1024 * 1024


def _department(pk) -> Department:
    try:
        return get_object_or_404(Department, pk=int(pk))
    except (TypeError, ValueError) as exc:
        raise Http404 from exc


def _college(request) -> College | None:
    """The college chosen in a form: an existing one, a new name, or none."""
    new = (request.POST.get("new_college") or "").strip()
    if new:
        return departments.college_named(new)
    chosen = request.POST.get("college") or ""
    return College.objects.filter(pk=chosen).first() if chosen.isdigit() else None


def _choices():
    return {
        "active_departments": Department.objects.filter(active=True).order_by("name"),
        "colleges": College.objects.order_by("name"),
    }


@staff_member_required
def department_list(request):
    """Every department with its subjects, courses, college and chairs; subjects with none; differences."""
    if request.method == "POST":
        return _list_action(request)
    status = departments.status()
    dmap = departments.DepartmentMap()
    rows = departments.overview()
    return render(
        request,
        "syllabrary/departments.html",
        {
            "status": status,
            "rows": [r for r in rows if r["department"].active],
            "retired": [r for r in rows if not r["department"].active],
            "waiting": departments.unassigned(dmap),
            "differences": departments.differences(dmap),
            "history": DepartmentRefresh.objects.all()[:10],
            "columns": field_map(),
            "docs_url": f"{settings.DOCS_URL}departments/",
            **_choices(),
        },
    )


def _list_action(request):
    action = request.POST.get("action", "")
    back = redirect(reverse("syllabrary:departments"))
    try:
        if action == "assign":
            subject = (request.POST.get("subject") or "").strip().upper()
            dept = _department(request.POST.get("department"))
            departments.move_subject(subject, dept, request)
            messages.success(request, f"{subject} is now in {dept.name}.")
            return redirect(reverse("syllabrary:departments") + "#waiting-heading")
        if action == "add":
            dept = departments.add_department(request.POST.get("name", ""), _college(request), request)
            subjects = [s for s in (request.POST.get("subjects") or "").replace(",", " ").upper().split() if s]
            for s in subjects:
                departments.move_subject(s, dept, request)
            messages.success(
                request, f"Added {dept.name}." + (f" Subjects: {', '.join(subjects)}." if subjects else "")
            )
            return redirect("syllabrary:department", pk=dept.pk)
        if action == "use_official":
            return _use_official(request)
    except MappingError as exc:
        messages.error(request, str(exc))
        return back
    raise Http404


def _use_official(request):
    """Make one subject or course follow what the official table said."""
    subject = (request.POST.get("subject") or "").strip().upper()
    number = (request.POST.get("number") or "").strip().upper()
    wanted = next(
        (d for d in departments.differences() if d["subject"] == subject and d["number"] == number),
        None,
    )
    if wanted is None or wanted["official_department"] is None:
        messages.error(request, "That difference is gone, or the official table names a retired department.")
        return redirect("syllabrary:departments")
    dept = wanted["official_department"]
    if number:
        departments.move_course(subject, number, dept, request)
    else:
        departments.move_subject(subject, dept, request)
    messages.success(request, f"{wanted['label']} now follows the official table: {dept.name}.")
    return redirect(reverse("syllabrary:departments") + "#differs-heading")


SLOW_SOURCE = (
    "Reading the whole course catalog from the SIS takes several minutes, so it isn't done from this page. "
    "It is read after every schedule sync, or run the sync_departments command."
)


@staff_member_required
@require_POST
def refresh(request):
    """Read the official department table now."""
    if not configured():
        messages.error(request, "No department table is set up. Upload a CSV instead, or see the steps below.")
        return redirect("syllabrary:departments")
    if not departments.status()["page_refresh"]:
        messages.error(request, SLOW_SOURCE)
        return redirect("syllabrary:departments")
    run = departments.refresh(trigger="page", username=request.user.get_username(), request=request)
    _report(request, run)
    return redirect("syllabrary:departments")


@staff_member_required
@require_POST
def upload(request):
    """Apply an uploaded CSV with the same columns as the official table. It only fills gaps, too."""
    f = request.FILES.get("file")
    if f is None:
        messages.error(request, "Choose a CSV file to upload.")
        return redirect("syllabrary:departments")
    if f.size > MAX_UPLOAD:
        messages.error(request, "That file is larger than 5 MB; is it the right one?")
        return redirect("syllabrary:departments")
    _report(request, departments.upload(f.read(), request))
    return redirect("syllabrary:departments")


def _report(request, run: DepartmentRefresh) -> None:
    if run.status == DepartmentRefresh.FAILED:
        messages.error(request, f"Nothing was changed. {run.error}")
        return
    messages.success(
        request,
        f"Read {run.rows} rows: added {run.subjects_added} subjects and {run.courses_added} single courses "
        f"({run.new_departments} new departments). {run.differs} rows differ from choices already made "
        "here and were left alone.",
    )
    for warning in run.warnings:
        messages.warning(request, warning)


@staff_member_required
def department_detail(request, pk):
    """One department: rename it, change its college, move its subjects and courses, merge or retire it."""
    dept = _department(pk)
    if request.method == "POST":
        return _detail_action(request, dept)
    row = next(r for r in departments.overview() if r["department"].pk == dept.pk)
    return render(
        request,
        "syllabrary/department.html",
        {
            "dept": dept,
            "row": row,
            "others": Department.objects.filter(active=True).exclude(pk=dept.pk).order_by("name"),
            **_choices(),
        },
    )


def _detail_action(request, dept: Department):
    action = request.POST.get("action", "")
    here = redirect("syllabrary:department", pk=dept.pk)
    try:
        if action == "edit":
            changed = departments.update_department(
                dept, request.POST.get("name", ""), _college(request), request.POST.get("official_names", ""), request
            )
            messages.success(request, "Saved." if changed else "Nothing changed.")
        elif action == "move_subject":
            subject = (request.POST.get("subject") or "").strip().upper()
            to = _department(request.POST.get("to"))
            departments.move_subject(subject, to, request)
            messages.success(request, f"{subject} moved to {to.name}.")
        elif action == "add_subject":
            subject = (request.POST.get("subject") or "").strip().upper()
            left = departments.move_subject(subject, dept, request)
            messages.success(
                request, f"{subject} is now in {dept.name}." + (f" (It left {', '.join(left)}.)" if left else "")
            )
        elif action == "move_course":
            subject, number = departments.split_course(request.POST.get("course", ""))
            if not subject:
                raise MappingError("Enter a course as subject and number, such as ENGL 3105.")
            to = _department(request.POST.get("to")) if request.POST.get("to") else dept
            departments.move_course(subject, number, to, request)
            messages.success(request, f"{subject} {number} is now in {to.name}.")
        elif action == "reset_course":
            o = get_object_or_404(CourseDepartment, pk=request.POST.get("override") or 0)
            departments.reset_course(o.subject, o.number, request)
            messages.success(request, f"{o.subject} {o.number} follows its subject again.")
        elif action == "merge":
            into = _department(request.POST.get("into"))
            moved = departments.merge(dept, into, request)
            messages.success(
                request,
                f"Merged {dept.name} into {into.name}: {len(moved['subjects'])} subjects, {moved['courses']} "
                f"single courses, {moved['grants']} access grants and {moved['shared']} shared sections moved. "
                f"{dept.name} is now retired.",
            )
            return redirect("syllabrary:department", pk=into.pk)
        elif action == "retire":
            departments.retire(dept, request)
            messages.success(request, f"{dept.name} is retired.")
            return redirect("syllabrary:departments")
        elif action == "restore":
            departments.restore(dept, request)
            messages.success(request, f"{dept.name} is active again. Give it subjects below.")
        else:
            raise Http404
    except MappingError as exc:
        messages.error(request, str(exc))
    return here
