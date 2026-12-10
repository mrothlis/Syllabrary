"""Syllabus compliance dashboard.

Shows, for one term, which sections have a published syllabus, which have one
in draft or in review, and which have none, so administrators and department
chairs can follow up before registration. Sections no longer listed in the SIS
(usually cancelled) are left out.

Administrators (staff) see every section. Department chairs, set in the admin
under Departments, see the subjects of the departments they chair.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from . import access, audit
from .departments import DepartmentMap
from .models import Department, Section, SiteSettings, Syllabus, Term, term_sort_key

NONE = "none"
STATUS_LABELS = {
    NONE: "Not started",
    Syllabus.Status.DRAFT: "Draft",
    Syllabus.Status.SUBMITTED: "In review",
    Syllabus.Status.PUBLISHED: "Published",
}
# Order used for "best" status when a section somehow has several syllabi,
# and for listing statuses from least to most complete.
STATUS_ORDER = [NONE, Syllabus.Status.DRAFT, Syllabus.Status.SUBMITTED, Syllabus.Status.PUBLISHED]
UNPUBLISHED = "unpublished"
STATUS_FILTERS = [("", "All statuses"), (UNPUBLISHED, "Not published (any)")] + [
    (s, STATUS_LABELS[s]) for s in STATUS_ORDER
]
NO_DEPARTMENT = "No department"


@dataclass
class Row:
    section: Section
    status: str
    syllabus: Syllabus | None
    departments: list[str]
    can_edit: bool = False
    can_start: bool = False

    @property
    def status_label(self) -> str:
        return STATUS_LABELS[self.status]

    @property
    def instructor_names(self) -> str:
        return "; ".join(i.name for i in self.section.instructors.all()) or "Staff"


@dataclass
class Tally:
    name: str
    params: dict = field(default_factory=dict)
    counts: dict = field(default_factory=lambda: dict.fromkeys(STATUS_ORDER, 0))

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def published(self) -> int:
        return self.counts[Syllabus.Status.PUBLISHED]

    @property
    def missing(self) -> int:
        return self.total - self.published

    @property
    def percent(self) -> int:
        # Rounded down, so 100% only ever means every section is done.
        return 100 * self.published // self.total if self.total else 0

    def segments(self) -> list[dict]:
        return [{"status": s, "label": STATUS_LABELS[s], "count": self.counts[s]} for s in reversed(STATUS_ORDER)]


# --- Who sees what ---------------------------------------------------------------


def chaired_departments(user):
    if not user.is_authenticated:
        return Department.objects.none()
    return Department.objects.filter(chairs=user, active=True)


def can_view(user) -> bool:
    return user.is_authenticated and (
        user.is_staff or chaired_departments(user).exists() or access.area_grants(user).exists()
    )


def _visible_departments(user) -> list[Department]:
    """Every department for staff; else those the user chairs or has a department or college grant for."""
    if user.is_staff:
        return list(Department.objects.filter(active=True))
    found = {d.pk: d for d in chaired_departments(user)}
    found.update({d.pk: d for d in access.area_departments(user)})
    return sorted(found.values(), key=lambda d: d.name)


# --- Building the report ---------------------------------------------------------------


def default_term(terms: list[Term]) -> Term | None:
    """The earliest term that has not ended yet; failing that, the newest term."""
    today = timezone.localdate()
    upcoming = sorted(
        (t for t in terms if t.end_date and t.end_date >= today), key=lambda t: (t.start_date or t.end_date, t.code)
    )
    if upcoming:
        return upcoming[0]
    return max(terms, key=term_sort_key) if terms else None


def _best(syllabi) -> Syllabus | None:
    return max(syllabi, key=lambda s: (STATUS_ORDER.index(s.status), s.updated), default=None)


def build_report(user, params) -> dict:
    """Filter the term's sections as requested and tally them. Raises PermissionDenied."""
    if not can_view(user):
        raise PermissionDenied
    departments = _visible_departments(user)
    dmap = DepartmentMap()
    visible = {d.pk for d in departments}

    terms = list(Term.objects.filter(sections__listed=True).distinct())
    term = next((t for t in terms if t.code == params.get("term")), None) or default_term(terms)

    qs = Section.objects.none()
    if term:
        qs = Section.objects.filter(term=term, listed=True)
    if not user.is_staff:
        qs = qs.filter(dmap.q(visible))

    subjects = sorted(set(qs.values_list("course__subject", flat=True)))

    department = next((d for d in departments if str(d.pk) == params.get("department", "")), None)
    subject = params.get("subject", "").strip().upper()
    instructor = params.get("instructor", "").strip()
    status = params.get("status", "")
    if status not in dict(STATUS_FILTERS):
        status = ""

    if department:
        qs = qs.filter(dmap.q([department.pk]))
    if subject:
        qs = qs.filter(course__subject=subject)
    if instructor:
        qs = qs.filter(instructors__name__icontains=instructor).distinct()

    qs = (
        qs.select_related("course", "term")
        .prefetch_related("instructors", Prefetch("syllabi", queryset=Syllabus.objects.order_by()))
        .order_by("course__subject", "course__number", "section_number", "crn")
    )

    editable_departments = None if user.is_staff else {d.pk for d in access.area_departments(user)}
    rows = []
    for sec in qs:
        best = _best(sec.syllabi.all())
        in_departments = dmap.departments_for(sec.course.subject, sec.course.number)
        editor = editable_departments is None or any(d.pk in editable_departments for d in in_departments)
        rows.append(
            Row(
                sec,
                best.status if best else NONE,
                best,
                [d.name for d in in_departments if d.pk in visible],
                can_edit=editor and best is not None,
                can_start=editor and best is None,
            )
        )

    overall = Tally("All sections")
    by_department = bool(departments) and not department and not subject
    groups: dict[str, Tally] = {}
    for r in rows:
        overall.counts[r.status] += 1
        if by_department:
            keys = r.departments or [NO_DEPARTMENT]
        else:
            keys = [r.section.course.subject]
        for k in keys:
            if k not in groups:
                groups[k] = Tally(k, _group_params(k, by_department, departments))
            groups[k].counts[r.status] += 1
    group_list = sorted(groups.values(), key=lambda g: (g.name == NO_DEPARTMENT, g.name))

    if status == UNPUBLISHED:
        rows = [r for r in rows if r.status != Syllabus.Status.PUBLISHED]
    elif status:
        rows = [r for r in rows if r.status == status]

    return {
        "terms": terms,
        "term": term,
        "departments": departments,
        "subjects": subjects,
        "status_filters": STATUS_FILTERS,
        "filters": {
            "term": term.code if term else "",
            "department": str(department.pk) if department else "",
            "subject": subject,
            "instructor": instructor,
            "status": status,
        },
        "department": department,
        "overall": overall,
        "groups": group_list,
        "group_by": "department" if by_department else "subject",
        "rows": rows,
    }


def _group_params(name: str, by_department: bool, departments) -> dict:
    if not by_department:
        return {"subject": name}
    dept = next((d for d in departments if d.name == name), None)
    return {"department": dept.pk} if dept else {}


# --- Views -------------------------------------------------------------------


@login_required
def dashboard(request):
    report = build_report(request.user, request.GET)
    page = Paginator(report["rows"], 100).get_page(request.GET.get("page"))
    query = {k: v for k, v in report["filters"].items() if v}
    return render(
        request,
        "syllabrary/compliance.html",
        {
            **report,
            "page": page,
            "query": query,
            "has_actions": any(r.can_edit or r.can_start for r in page.object_list),
        },
    )


def _safe(value) -> str:
    """Stop spreadsheet programs from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@login_required
def export_csv(request):
    report = build_report(request.user, request.GET)
    term = report["term"]
    name = slugify(f"syllabus-compliance-{term.code if term else 'none'}") + ".csv"
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    audit.record("export.compliance_csv", request, term=term.code if term else "-", file=name)
    response.write("﻿")  # so Excel reads the file as UTF-8
    writer = csv.writer(response)
    writer.writerow(
        [
            "Term",
            "Subject",
            "Course number",
            "Section",
            SiteSettings.section_label(),
            "Course title",
            "Department",
            "Instructors",
            "Instructor emails",
            "Status",
            "Syllabus last updated",
            "Published on",
            "Public link",
        ]
    )
    base = f"{request.scheme}://{request.get_host()}"
    for r in report["rows"]:
        s, syl = r.section, r.syllabus
        published = r.status == Syllabus.Status.PUBLISHED
        writer.writerow(
            [
                _safe(v)
                for v in [
                    s.term.name,
                    s.course.subject,
                    s.course.number,
                    s.section_number,
                    s.crn,
                    s.course.title,
                    "; ".join(r.departments),
                    r.instructor_names,
                    "; ".join(i.email for i in s.instructors.all() if i.email),
                    r.status_label,
                    syl.updated.date().isoformat() if syl else "",
                    syl.published_at.date().isoformat() if published and syl.published_at else "",
                    base + reverse("syllabrary:section_link", args=[s.term.code, s.crn]) if published else "",
                ]
            ]
        )
    return response
