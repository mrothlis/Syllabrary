"""The "Start a new term" checklist administrators work through each term.

Some steps tick themselves from live data (the term's sections are loaded,
its dates are set, instructors can sign in, syllabi are posted). Others need
a person's judgement (the template and shared text still say the right
thing), so an administrator marks them done; that is kept per term in
TermChecklistItem and in the audit trail.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from . import sitecheck, sync_runs
from .models import Instructor, Section, SharedSection, Syllabus, SyllabusTemplate, Term, TermChecklistItem

# Steps an administrator marks done by hand.
MANUAL = {"template", "shared-text", "remind"}


@dataclass
class Step:
    key: str
    title: str
    done: bool
    detail: str
    url: str = ""
    action: str = ""
    warning: str = ""
    manual: bool = False
    marked_by: str = ""
    marked_at: object = None


def choose_term(code: str | None = None) -> Term | None:
    """The term asked for, else the next term to start, else the newest."""
    if code:
        term = Term.objects.filter(code=code).first()
        if term:
            return term
    today = timezone.localdate()
    upcoming = Term.objects.filter(start_date__gte=today).order_by("start_date", "code").first()
    if upcoming:
        return upcoming
    return Term.objects.filter(Term.not_ended_q()).order_by("start_date", "code").first() or Term.objects.first()


def term_instructors(term: Term):
    return Instructor.objects.filter(sections__term=term, sections__listed=True).distinct().order_by("name")


def _plural(n: int, word: str, plural: str = "") -> str:
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def steps(term: Term) -> list[Step]:
    marks = {m.key: m for m in TermChecklistItem.objects.filter(term=term)}
    sections = Section.objects.filter(term=term, listed=True)
    section_count = sections.count()
    sync_on = sync_runs.automatic_sync_on()
    out: list[Step] = []

    # 1. The site is healthy.
    checks = sitecheck.run_all(check_certificate=False)
    failing = [c.title for c in checks if c.status == sitecheck.FAIL]
    out.append(
        Step(
            "health",
            "Check the site is healthy",
            not failing,
            "Every check on the Site check page is fine or only needs a look."
            if not failing
            else "Needs fixing first: " + ", ".join(failing) + ".",
            reverse("syllabrary:site_check"),
            "Open Site check",
        )
    )

    # 2. The schedule is loaded.
    warning = ""
    if settings.SIS_SYNC_TERMS and term.code not in settings.SIS_SYNC_TERMS:
        warning = (
            f"SIS_SYNC_TERMS lists {', '.join(settings.SIS_SYNC_TERMS)}, not {term.code}, so the nightly sync "
            "won't update this term. Add it to SIS_SYNC_TERMS."
        )
    out.append(
        Step(
            "schedule",
            "Load the term's course schedule",
            section_count > 0,
            f"{_plural(section_count, 'section')} loaded for {term.name}."
            if section_count
            else f"No sections for {term.name} yet. "
            + (
                "Run the sync once the term is in your SIS."
                if sync_on
                else "Upload the term's sections, or connect your SIS so new terms come in by themselves."
            ),
            reverse("syllabrary:schedule_sync" if sync_on else "syllabrary:import_schedule"),
            "Open Schedule sync" if sync_on else "Import the schedule",
            warning=warning,
        )
    )

    # 2b. Every subject in the term has a department (only when departments are used).
    from .departments import DepartmentMap

    dmap = DepartmentMap()
    if dmap.departments:
        courses = sections.values_list("course__subject", "course__number").distinct()
        missing = sorted({s.upper() for s, n in courses if not dmap.departments_for(s, n)})
        out.append(
            Step(
                "departments",
                "Give every subject a department",
                not missing,
                "Every subject in the term has a department, so chairs see all their sections."
                if not missing
                else f"No department yet for {', '.join(missing[:12])}"
                + (f" and {len(missing) - 12} more" if len(missing) > 12 else "")
                + ". Chairs don't see these sections until they have one.",
                reverse("syllabrary:departments"),
                "Open Departments",
            )
        )

    # 3. Term dates.
    dated = term.start_date is not None and term.end_date is not None
    out.append(
        Step(
            "dates",
            "Check the term's start and end dates",
            dated,
            f"{term.start_date:%B} {term.start_date.day} to {term.end_date:%B} {term.end_date.day}, {term.end_date.year}."
            if dated
            else "The term has no start or end date. The dashboard and syncs use them to know which term is current.",
            reverse("admin:syllabrary_term_change", args=[term.pk]),
            "Open the term",
        )
    )

    # 4. Template (manual).
    template = SyllabusTemplate.default()
    if template:
        parts = template.sections.all()
        detail = (
            f"Faculty fill in “{template.name}”: {_plural(parts.count(), 'section')}, "
            f"{parts.filter(required=True).count()} required. Update help text, required sections and "
            "locked wording for this term. Changes apply to syllabi from now on."
        )
        url = reverse("admin:syllabrary_syllabustemplate_change", args=[template.pk])
    else:
        detail, url = "There is no syllabus template yet.", reverse("admin:syllabrary_syllabustemplate_add")
    out.append(Step("template", "Review the syllabus template", False, detail, url, "Open the template", manual=True))

    # 5. Shared text (manual).
    shared = SharedSection.objects.filter(active=True)
    newest = shared.aggregate(newest=Max("updated"))["newest"]
    detail = f"{_plural(shared.count(), 'shared statement')} in use"
    detail += (
        f", last changed {timezone.localtime(newest):%B} {timezone.localtime(newest).day}, {newest.year}."
        if newest
        else "."
    )
    detail += " Check policy statements (accessibility, academic integrity, and the like) are current."
    out.append(
        Step(
            "shared-text",
            "Review shared policy text",
            False,
            detail,
            reverse("admin:syllabrary_sharedsection_changelist"),
            "Open shared text",
            manual=True,
        )
    )

    # 6. Sign-in.
    instructors = term_instructors(term)
    total = instructors.count()
    without = instructors.filter(user__isnull=True).count()
    if settings.SSO_ENABLED:
        done, detail = True, "Campus single sign-on is on, so instructors sign in with their campus account."
    elif not total:
        done, detail = False, "No instructors are assigned to this term's sections yet."
    else:
        done = without == 0
        detail = (
            f"All {_plural(total, 'instructor')} teaching this term can sign in."
            if done
            else f"{without} of {total} instructors teaching this term have no login. Select them in the admin, "
            "then use the “Create logins” action."
        )
    out.append(
        Step(
            "logins",
            "Make sure instructors can sign in",
            done,
            detail,
            reverse("admin:syllabrary_instructor_changelist") + ("?has_login=no" if without else ""),
            "Open instructors",
        )
    )

    # 7. Tell faculty (manual).
    out.append(
        Step(
            "remind",
            "Tell faculty their syllabi are open",
            False,
            f"Send the {_plural(total, 'instructor')} teaching this term a note: they can copy last term's "
            "syllabus forward or start a new one. A message to copy and the address list are below.",
            reverse("syllabrary:new_term_instructors", args=[term.code]),
            "Download the instructor list (CSV)",
            manual=True,
        )
    )

    # 8. Progress.
    syllabi = Syllabus.objects.filter(term=term)
    posted = sections.filter(syllabi__in=syllabi.filter(status=Syllabus.Status.PUBLISHED)).distinct().count()
    out.append(
        Step(
            "progress",
            "Follow progress on the compliance dashboard",
            section_count > 0 and posted >= section_count,
            f"{posted} of {_plural(section_count, 'section')} have a published syllabus."
            if section_count
            else "Nothing to follow until the schedule is loaded.",
            reverse("syllabrary:compliance") + f"?term={term.code}",
            "Open the dashboard",
        )
    )

    for step in out:
        if step.manual and step.key in marks:
            step.done = True
            step.marked_by = marks[step.key].done_by
            step.marked_at = marks[step.key].done_at
    return out


def reminder_text(term: Term, site_url: str, help_contact: str = "") -> str:
    """A note administrators can paste into their own email to faculty."""
    lines = [
        f"Subject: Your {term.name} syllabi are open",
        "",
        "Hello,",
        "",
        f"Syllabi for {term.name} can now be written and published.",
        "",
        f"1. Sign in at {site_url or '[your Syllabrary address]'}/my/",
        "2. To reuse last term's syllabus, open it and choose “Copy to another term”. "
        "To start fresh, choose “Start a syllabus”.",
        "3. Check the dates, schedule and anything else that changed, then publish.",
        "",
    ]
    if term.start_date:
        lines.append(f"Please publish before classes start on {term.start_date:%B} {term.start_date.day}.")
        lines.append("")
    if help_contact:
        lines.append(f"Questions? Contact {help_contact}.")
        lines.append("")
    lines.append("Thank you.")
    return "\n".join(lines)
