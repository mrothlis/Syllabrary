"""The department mapping: which department (and so which college) each course belongs to.

A course belongs to the department that lists its subject prefix, unless a
:class:`~syllabrary.models.CourseDepartment` moves that one course to another
department. Retired departments own nothing. Everything that groups or limits
by department asks :class:`DepartmentMap`: the compliance dashboard, chairs and
department or college editors (access.py), shared syllabus text, and the
Sharing page. So a change on the Departments page applies everywhere at once.

Where the mapping comes from:

1. **The official department table** (integrations/departments): by default
   the SIS course catalog (for Banner, the public class search), or a table,
   view or CSV that campus IT provides. :func:`refresh` reads it after every
   schedule sync and **only fills gaps**: a subject nobody has placed yet goes
   to the department the table names (created if new), and a course the table
   places somewhere other than its subject gets a course exception, unless an
   administrator already placed it. Nothing an administrator chose is undone;
   where the table disagrees, the Departments page lists the difference.
2. **Administrators**, on the Departments page (department_views.py): move a
   subject or a single course, add, rename, merge, retire and restore
   departments, and assign subjects that have none. Every change is recorded
   in the audit trail.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from integrations.departments.base import DepartmentSourceError, MappingRow
from integrations.departments.registry import configured, get_source, source_name

from . import audit
from .models import AccessGrant, College, Course, CourseDepartment, Department, DepartmentRefresh, Section, Term


def split_course(text: str) -> tuple[str, str]:
    """'ENGL 3105' (or 'engl-3105', 'ENGL3105') -> ('ENGL', '3105'); ('', '') if it isn't a course."""
    import re

    m = re.fullmatch(r"\s*([A-Za-z]{1,10})[\s\-_]*([0-9][0-9A-Za-z]{0,9})\s*", text or "")
    return (m.group(1).upper(), m.group(2).upper()) if m else ("", "")


# --- Looking up a course's department --------------------------------------------------------


class DepartmentMap:
    """Active departments and course exceptions, loaded once (two queries)."""

    def __init__(self):
        self.departments = list(Department.objects.filter(active=True).select_related("college"))
        self.by_pk = {d.pk: d for d in self.departments}
        self.by_subject: dict[str, list[Department]] = defaultdict(list)
        for d in self.departments:
            for s in d.subject_list():
                self.by_subject[s].append(d)
        self.overrides: dict[tuple[str, str], Department] = {}
        for o in CourseDepartment.objects.all():
            if o.department_id in self.by_pk:
                self.overrides[(o.subject, o.number)] = self.by_pk[o.department_id]

    def departments_for(self, subject: str, number: str = "") -> list[Department]:
        """The course's department (a list: a subject typed into two departments in the admin is in both)."""
        subject, number = (subject or "").upper(), (number or "").upper()
        moved = self.overrides.get((subject, number)) if number else None
        if moved is not None:
            return [moved]
        return list(self.by_subject.get(subject, []))

    def department_ids(self, subject: str, number: str = "") -> set[int]:
        return {d.pk for d in self.departments_for(subject, number)}

    def college_ids(self, subject: str, number: str = "") -> set[int]:
        return {d.college_id for d in self.departments_for(subject, number) if d.college_id}

    def q(self, department_ids, prefix: str = "course__") -> Q:
        """A filter for courses (prefix "") or anything with a course (prefix "course__") in these departments."""
        ids = set(department_ids)
        subjects = {s for d in self.departments if d.pk in ids for s in d.subject_list()}
        moved_in = [k for k, d in self.overrides.items() if d.pk in ids]
        moved_out = [k for k, d in self.overrides.items() if d.pk not in ids and k[0] in subjects]

        def course(k):
            return Q(**{f"{prefix}subject": k[0], f"{prefix}number": k[1]})

        q = Q(**{f"{prefix}subject__in": sorted(subjects)}) if subjects else Q(pk__in=[])
        for k in moved_out:
            q &= ~course(k)
        for k in moved_in:
            q |= course(k)
        return q

    def subjects_touching(self, department_ids) -> set[str]:
        """Every subject with a course in these departments (a superset is fine: used to scope republishing)."""
        ids = set(department_ids)
        subjects = {s for d in self.departments if d.pk in ids for s in d.subject_list()}
        subjects |= {k[0] for k, d in self.overrides.items() if d.pk in ids}
        return subjects


# --- Reading the official table ----------------------------------------------------------------


@dataclass
class Result:
    rows: int = 0
    subjects_added: int = 0
    courses_added: int = 0
    new_departments: int = 0
    new_colleges: int = 0
    differs: int = 0
    warnings: list[str] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)


def _names_index() -> dict[str, Department]:
    """Lowercase name -> department: names in the official table first, then current names."""
    found: dict[str, Department] = {}
    everything = list(Department.objects.all().order_by("-active", "name"))
    for d in everything:
        for n in d.official_names():
            found.setdefault(n.lower(), d)
    for d in everything:
        found.setdefault(d.name.lower(), d)
    return found


def _unique_name(name: str) -> str:
    name = name.strip()[:200]
    if not Department.objects.filter(name=name).exists():
        return name
    n = 2
    while Department.objects.filter(name=f"{name[:190]} ({n})").exists():
        n += 1
    return f"{name[:190]} ({n})"


def with_subject_rows(rows: list[MappingRow]) -> list[MappingRow]:
    """Add a subject row for each subject the table lists only course by course.

    A table with one row per course (the natural shape of a Banner course
    catalog view) then places each subject in the department that owns most of
    its courses, and only the courses owned elsewhere become single-course
    exceptions.
    """
    listed = {r.subject for r in rows if not r.course_number}
    counts: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.course_number and r.subject not in listed:
            counts[r.subject][(r.department, r.college)] += 1
    derived = [
        MappingRow(subject=subject, department=dept, college=college)
        for subject, c in sorted(counts.items())
        for (dept, college), _ in c.most_common(1)
    ]
    return derived + list(rows)


def apply(rows: list[MappingRow], result: Result | None = None) -> Result:
    """Fill the gaps in the mapping from the official table. Never moves anything already placed."""
    result = result or Result()
    result.rows = len(rows)
    names = _names_index()
    colleges: dict[str, College] = {}

    def college_for(name: str) -> College | None:
        if not name:
            return None
        if name.lower() not in colleges:
            college = College.objects.filter(name__iexact=name).first()
            if college is None:
                college = College.objects.create(name=name[:200])
                result.new_colleges += 1
                result.changes.append({"what": "new_college", "college": college.name})
            colleges[name.lower()] = college
        return colleges[name.lower()]

    def department_for(row: MappingRow) -> Department | None:
        """The department the row names, created if new. None (with a note) if it was retired."""
        dept = names.get(row.department.lower())
        if dept is None:
            dept = Department.objects.create(
                name=_unique_name(row.department), sis_names=row.department, college=college_for(row.college)
            )
            names[row.department.lower()] = dept
            result.new_departments += 1
            result.changes.append({"what": "new_department", "department": dept.name})
        if not dept.active:
            what = " ".join(p for p in row.key if p)
            result.changes.append({"what": "retired", "course": what, "department": dept.name})
            return None
        return dept

    with transaction.atomic():
        current = DepartmentMap()
        for row in [r for r in rows if not r.course_number]:
            placed = current.by_subject.get(row.subject)
            if placed:
                official = names.get(row.department.lower())
                if official is None or official.pk not in {d.pk for d in placed}:
                    result.differs += 1
                continue
            dept = department_for(row)
            if dept is None:
                continue
            dept.subjects = f"{dept.subjects}, {row.subject}" if dept.subjects else row.subject
            if dept.college_id is None and row.college:
                dept.college = college_for(row.college)
            dept.save()
            current.by_subject[row.subject].append(dept)
            result.subjects_added += 1
            result.changes.append({"what": "subject", "subject": row.subject, "department": dept.name})

        overrides = {(o.subject, o.number): o for o in CourseDepartment.objects.select_related("department")}
        for row in [r for r in rows if r.course_number]:
            existing = overrides.get(row.key)
            if existing is not None:
                official = names.get(row.department.lower())
                if official is None or official.pk != existing.department_id:
                    result.differs += 1
                continue
            official = names.get(row.department.lower())
            if official is not None and official.pk in {d.pk for d in current.by_subject.get(row.subject, [])}:
                continue  # its subject's department already: nothing to add
            dept = department_for(row)
            if dept is None:
                continue
            CourseDepartment.objects.create(subject=row.subject, number=row.course_number, department=dept)
            result.courses_added += 1
            result.changes.append(
                {"what": "course", "course": f"{row.subject} {row.course_number}", "department": dept.name}
            )
    return result


def refresh(
    trigger: str = "sync_departments",
    username: str = "",
    request=None,
    source=None,
    rows: list[MappingRow] | None = None,
    dry_run: bool = False,
) -> DepartmentRefresh | Result:
    """Read the official table (or use ``rows``, e.g. an uploaded CSV), fill the gaps, and record the run.

    With dry_run, nothing is saved or recorded; the Result says what would change.
    """
    if dry_run:
        rows = with_subject_rows(rows if rows is not None else (source or get_source()).read())
        with transaction.atomic():
            result = apply(rows)
            transaction.set_rollback(True)
        return result

    run = DepartmentRefresh.objects.create(trigger=trigger[:20], username=username[:150])
    result = Result()
    error = ""
    try:
        if rows is None:
            src = source or get_source()
            run.source = src.name[:40]
            rows = src.read()
        else:
            run.source = "upload"
        if not rows:
            result.warnings.append(
                "The department table has no rows, so nothing was added. If that is wrong, ask IT to check the export."
            )
        else:
            rows = with_subject_rows(rows)
            apply(rows, result)
            run.mapping = [[r.subject, r.course_number, r.department, r.college] for r in rows]
    except DepartmentSourceError as exc:
        error = str(exc)
    except Exception as exc:
        error = f"Stopped by an unexpected error: {type(exc).__name__}: {exc}"
        _finish(run, result, error, request)
        raise
    _finish(run, result, error, request)
    return run


def _finish(run: DepartmentRefresh, result: Result, error: str, request) -> None:
    run.finished = timezone.now()
    for f in ("rows", "subjects_added", "courses_added", "new_departments", "new_colleges", "differs"):
        setattr(run, f, getattr(result, f))
    run.error = error
    run.warnings = list(result.warnings)
    run.changes = result.changes[: DepartmentRefresh.KEEP_CHANGES]
    if error:
        run.status = DepartmentRefresh.FAILED
    elif result.warnings:
        run.status = DepartmentRefresh.WARNING
    else:
        run.status = DepartmentRefresh.OK
    run.save()
    audit.record(
        "departments.refreshed",
        request,
        include_ip=request is not None,
        id=run.pk,
        status=run.status,
        source=run.source,
        trigger=run.trigger,
        rows=run.rows,
        subjects_added=run.subjects_added,
        courses_added=run.courses_added,
        new_departments=run.new_departments,
        new_colleges=run.new_colleges,
        differs=run.differs,
        error=error[:300],
    )
    old = DepartmentRefresh.objects.values_list("pk", flat=True)[DepartmentRefresh.KEEP :]
    DepartmentRefresh.objects.filter(pk__in=list(old)).delete()


def upload(data: bytes, request=None) -> DepartmentRefresh:
    """Apply a CSV an administrator uploaded (same columns as the official table)."""
    from integrations.departments.sources import parse_csv

    username = request.user.get_username() if request is not None else ""
    try:
        rows = parse_csv(data, "uploaded file")
    except DepartmentSourceError as exc:
        run = DepartmentRefresh.objects.create(trigger="upload", username=username[:150], source="upload")
        _finish(run, Result(), str(exc), request)
        return run
    return refresh(trigger="upload", username=username, request=request, rows=rows)


def last_mapping() -> DepartmentRefresh | None:
    """The newest run that read a table (a failed or empty run doesn't replace it)."""
    return (
        DepartmentRefresh.objects.exclude(status__in=[DepartmentRefresh.FAILED, DepartmentRefresh.RUNNING])
        .exclude(mapping=[])
        .first()
    )


# --- What the page shows -------------------------------------------------------------------------


def _official(run: DepartmentRefresh | None) -> dict[tuple[str, str], tuple[str, str]]:
    if run is None:
        return {}
    return {(s, n or ""): (d, c) for s, n, d, c in run.mapping}


def current_courses():
    """Courses with a listed section in a term that has not ended."""
    terms = Term.objects.filter(Term.not_ended_q()).values("pk")
    return Course.objects.filter(sections__listed=True, sections__term__in=terms).distinct()


def unassigned(dmap: DepartmentMap | None = None) -> list[dict]:
    """Subjects in the current schedule with courses that belong to no department, with the table's suggestion."""
    dmap = dmap or DepartmentMap()
    official = _official(last_mapping())
    names = _names_index()
    waiting: dict[str, dict] = {}
    for c in current_courses().annotate(n=Count("sections")).order_by("subject", "number"):
        if dmap.departments_for(c.subject, c.number):
            continue
        entry = waiting.setdefault(c.subject.upper(), {"subject": c.subject.upper(), "courses": [], "sections": 0})
        entry["courses"].append(c)
        entry["sections"] += c.n
    for entry in waiting.values():
        suggested = official.get((entry["subject"], ""))
        entry["suggestion"] = suggested[0] if suggested else ""
        dept = names.get(suggested[0].lower()) if suggested else None
        entry["suggested_department"] = dept if dept is not None and dept.active else None
        entry["suggestion_retired"] = dept is not None and not dept.active
    return sorted(waiting.values(), key=lambda e: e["subject"])


def differences(dmap: DepartmentMap | None = None) -> list[dict]:
    """Where an administrator's choice differs from what the official table said last time."""
    run = last_mapping()
    if run is None:
        return []
    dmap = dmap or DepartmentMap()
    names = _names_index()
    overrides = {(o.subject, o.number): o for o in CourseDepartment.objects.select_related("department")}
    found = []
    for (subject, number), (dept_name, _college) in sorted(_official(run).items()):
        official = names.get(dept_name.lower())
        if number:
            here = overrides.get((subject, number))
            if here is None:
                continue  # in its subject's department, as the table also says, or a gap the next refresh fills
            ours = [here.department] if here.department.active else []
        else:
            ours = list(dmap.by_subject.get(subject, []))
            if not ours:
                continue  # listed under "Needs a department" instead
        if official is not None and official.pk in {d.pk for d in ours}:
            continue
        found.append(
            {
                "subject": subject,
                "number": number,
                "label": f"{subject} {number}".strip(),
                "ours": ours,
                "official": dept_name,
                "official_department": official if official is not None and official.active else None,
                "official_retired": official is not None and not official.active,
            }
        )
    return found


def overview() -> list[dict]:
    """Every department with its subjects, course exceptions, college, chairs and current sections."""
    dmap = DepartmentMap()
    depts = list(
        Department.objects.select_related("college")
        .prefetch_related("chairs", "course_overrides")
        .order_by("-active", "name")
    )
    overrides_by_subject: dict[str, list[CourseDepartment]] = defaultdict(list)
    for o in CourseDepartment.objects.select_related("department"):
        overrides_by_subject[o.subject].append(o)
    counts: dict[int, int] = defaultdict(int)
    terms = Term.objects.filter(Term.not_ended_q()).values("pk")
    rows = Section.objects.filter(listed=True, term__in=terms).values("course__subject", "course__number")
    for r in rows.annotate(n=Count("pk")):
        for pk in dmap.department_ids(r["course__subject"], r["course__number"]):
            counts[pk] += r["n"]
    out = []
    for d in depts:
        subjects = d.subject_list()
        out.append(
            {
                "department": d,
                "subjects": subjects,
                "moved_in": [o for o in d.course_overrides.all() if o.subject not in subjects],
                "kept": [o for o in d.course_overrides.all() if o.subject in subjects],
                "moved_out": [o for s in subjects for o in overrides_by_subject.get(s, []) if o.department_id != d.pk],
                "chairs": list(d.chairs.all()),
                "sections": counts.get(d.pk, 0),
            }
        )
    return out


def status() -> dict:
    """For the status box on the Departments and Schedule sync pages (and a Connections overview)."""
    on = configured()
    description, problem, page_refresh = "", "", on
    if source_name() not in ("", "off", "none", "manual"):
        try:
            src = get_source()
            description = src.describe()
            page_refresh = on and src.page_refresh
            if source_name() == "sis" and not on:
                problem = (
                    "The SIS adapter in use can't say which department owns a subject. Ask IT for a department "
                    "table (DEPARTMENT_SOURCE=csv, json or sql), upload a CSV, or place subjects by hand."
                )
        except DepartmentSourceError as exc:
            problem = str(exc)
    dmap = DepartmentMap()
    waiting = unassigned(dmap) if dmap.departments else []
    return {
        "on": on,
        "name": source_name(),
        "description": description,
        "problem": problem,
        "page_refresh": page_refresh,
        "last": DepartmentRefresh.objects.first(),
        "last_ok": last_mapping(),
        "departments": len(dmap.departments),
        "unassigned": len(waiting),
        "unassigned_sections": sum(e["sections"] for e in waiting),
        "differs": len(differences(dmap)) if dmap.departments else 0,
    }


# --- Administrator changes (each recorded in the audit trail) ----------------------------------------


class MappingError(ValueError):
    """A change that can't be made, with the reason in plain words."""


def _who(request) -> str:
    return request.user.get_username() if request is not None and hasattr(request, "user") else ""


@transaction.atomic
def move_subject(subject: str, to: Department, request=None) -> list[str]:
    """Put a subject in one department (taking it out of any other). Returns the departments it left."""
    subject = subject.strip().upper()
    if not subject or len(subject) > 10:
        raise MappingError("Enter a subject prefix, such as ENGL.")
    if not to.active:
        raise MappingError(f"{to.name} is retired. Restore it first, or choose another department.")
    left = []
    for d in Department.objects.filter(active=True).exclude(pk=to.pk):
        if subject in d.subject_list():
            d.subjects = ", ".join(s for s in d.subject_list() if s != subject)
            d.save()
            left.append(d.name)
    if subject not in to.subject_list():
        to.subjects = f"{to.subjects}, {subject}" if to.subjects else subject
        to.save()
    # A course exception that now points at the subject's own department is no longer an exception.
    for o in CourseDepartment.objects.filter(subject=subject, department=to):
        if not _official_course(subject, o.number):
            o.delete()
    audit.record("department.subject_moved", request, obj=to, subject=subject, left=", ".join(left) or "-")
    return left


def _official_course(subject: str, number: str) -> bool:
    return (subject, number) in _official(last_mapping())


@transaction.atomic
def move_course(subject: str, number: str, to: Department, request=None) -> None:
    """Put one course in a department, whatever its subject's department is."""
    subject, number = subject.strip().upper(), number.strip().upper()
    if not subject or not number or len(subject) > 10 or len(number) > 10:
        raise MappingError("Enter a course as subject and number, such as ENGL 3105.")
    if not to.active:
        raise MappingError(f"{to.name} is retired. Restore it first, or choose another department.")
    dmap = DepartmentMap()
    existing = CourseDepartment.objects.filter(subject=subject, number=number).first()
    previous = existing.department.name if existing else ", ".join(d.name for d in dmap.by_subject.get(subject, []))
    same_as_subject = to.pk in {d.pk for d in dmap.by_subject.get(subject, [])}
    if same_as_subject and not _official_course(subject, number):
        if existing:
            existing.delete()
    elif existing:
        existing.department, existing.set_by = to, _who(request)[:150]
        existing.save()
    else:
        CourseDepartment.objects.create(subject=subject, number=number, department=to, set_by=_who(request)[:150])
    audit.record(
        "department.course_moved", request, obj=to, course=f"{subject} {number}", previous=previous or "(none)"
    )


@transaction.atomic
def reset_course(subject: str, number: str, request=None) -> None:
    """Let a course follow its subject again."""
    o = CourseDepartment.objects.filter(subject=subject.upper(), number=number.upper()).first()
    if o is None:
        return
    o.delete()
    audit.record("department.course_reset", request, obj=o.department, course=f"{o.subject} {o.number}")


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise MappingError("Enter a name for the department.")
    if len(name) > 200:
        raise MappingError("The name is too long (200 characters at most).")
    return name


def college_named(name: str) -> College | None:
    name = " ".join((name or "").split())[:200]
    if not name:
        return None
    return College.objects.filter(name__iexact=name).first() or College.objects.create(name=name)


@transaction.atomic
def add_department(name: str, college: College | None = None, request=None) -> Department:
    name = _clean_name(name)
    if Department.objects.filter(name__iexact=name).exists():
        raise MappingError(f"There is already a department called {name}.")
    dept = Department.objects.create(name=name, college=college)
    audit.record("department.added", request, obj=dept, college=college.name if college else "-")
    return dept


@transaction.atomic
def update_department(dept: Department, name: str, college: College | None, official_names: str, request=None):
    """Rename, change college, or change the names the official table uses. Records what changed."""
    name = _clean_name(name)
    if name != dept.name and Department.objects.filter(name__iexact=name).exclude(pk=dept.pk).exists():
        raise MappingError(f"There is already a department called {name}.")
    names = "\n".join(dict.fromkeys(n.strip()[:200] for n in (official_names or "").splitlines() if n.strip()))
    changed = {}
    if name != dept.name:
        changed["renamed_from"] = dept.name
        if not names:
            # Keep finding this department under the name the official table knows it by.
            names = dept.name
        dept.name = name
    if (college.pk if college else None) != dept.college_id:
        changed["college"] = college.name if college else "(none)"
        dept.college = college
    if names != (dept.sis_names or "").strip():
        changed["official_names"] = names.replace("\n", "; ") or "(none)"
        dept.sis_names = names
    if changed:
        dept.save()
        audit.record("department.changed", request, obj=dept, **changed)
    return changed


@transaction.atomic
def merge(source: Department, into: Department, request=None) -> dict:
    """Move everything of ``source`` into ``into``, then retire ``source``."""
    if source.pk == into.pk:
        raise MappingError("Choose a different department to merge into.")
    source.refresh_from_db()
    into.refresh_from_db()
    if not into.active:
        raise MappingError(f"{into.name} is retired. Restore it first, or choose another department.")
    moved = {"subjects": source.subject_list()}
    into.subjects = ", ".join(sorted(set(into.subject_list()) | set(moved["subjects"])))
    official = into.official_names() + [
        n for n in source.official_names() + [source.name] if n not in into.official_names()
    ]
    into.sis_names = "\n".join(dict.fromkeys(official))
    if into.college_id is None and source.college_id:
        into.college_id = source.college_id
    into.save()
    source.subjects = ""
    source.sis_names = ""
    source.active = False
    source.save()
    moved["courses"] = 0
    for o in CourseDepartment.objects.filter(department=source):
        o.department = into
        o.save()
        moved["courses"] += 1
    chairs = list(source.chairs.all())
    if chairs:
        into.chairs.add(*chairs)
        source.chairs.clear()
    moved["grants"] = 0
    for g in AccessGrant.objects.filter(department=source):
        g.department = into
        g.save()
        moved["grants"] += 1
    moved["shared"] = 0
    for s in source.shared_sections.all():
        s.department = into
        s.save()
        moved["shared"] += 1
    audit.record(
        "department.merged",
        request,
        obj=into,
        merged=source.name,
        subjects=", ".join(moved["subjects"]) or "-",
        courses=moved["courses"],
        chairs=len(chairs),
        grants=moved["grants"],
        shared_text=moved["shared"],
    )
    return moved


@transaction.atomic
def retire(dept: Department, request=None) -> None:
    dept.refresh_from_db()
    if dept.subject_list() or dept.course_overrides.exists():
        raise MappingError(
            f"{dept.name} still has subjects or courses. Move them to another department first, or merge it "
            "into another department instead."
        )
    dept.active = False
    dept.save()
    audit.record("department.retired", request, obj=dept)


@transaction.atomic
def restore(dept: Department, request=None) -> None:
    dept.active = True
    dept.save()
    audit.record("department.restored", request, obj=dept)
