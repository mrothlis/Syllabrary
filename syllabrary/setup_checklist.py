"""The "Get started" checklist administrators see until a new site is set up."""

from dataclasses import dataclass

from django.conf import settings
from django.urls import reverse

from .models import Instructor, SharedSection, SiteSettings, SyllabusTemplate, TemplateSection, Term
from .sync_runs import automatic_sync_on


@dataclass
class Step:
    key: str
    title: str
    done: bool
    detail: str
    url: str
    action: str
    optional: bool = False


def _has_policy_text() -> bool:
    if SharedSection.objects.filter(active=True).exists():
        return True
    return TemplateSection.objects.filter(locked=True).exclude(boilerplate="").exists()


def steps() -> list[Step]:
    from integrations.models import LTIPlatform

    site = SiteSettings.load()
    named = not site.is_unbranded
    template = SyllabusTemplate.default()
    terms = Term.objects.count()
    sync_on = automatic_sync_on()
    logins = Instructor.objects.filter(user__isnull=False).count()
    platforms = LTIPlatform.objects.count()
    site_bits = []
    if named:
        site_bits.append(f"Institution: {site.institution_name}.")
    site_bits.append("A logo is set." if site.logo_src else "No logo yet (optional).")
    return [
        Step(
            "site",
            "Name your site and add your logo and colour",
            named,
            " ".join(site_bits)
            if named
            else "The site still says “Your Institution”. Add your institution's name, "
            "and if you like a logo and header colour.",
            reverse("admin:syllabrary_sitesettings_change", args=[site.pk]),
            "Open site settings",
        ),
        Step(
            "template",
            "Review the syllabus template",
            template is not None,
            f"Faculty fill in “{template.name}”, {template.sections.count()} sections. Check the sections, "
            "help text and which ones are required."
            if template
            else "There is no syllabus template yet, so faculty can't start a syllabus.",
            reverse("admin:syllabrary_syllabustemplate_change", args=[template.pk])
            if template
            else reverse("admin:syllabrary_syllabustemplate_add"),
            "Open the template" if template else "Add a template",
        ),
        Step(
            "policies",
            "Add your institution's policy statements",
            _has_policy_text(),
            "Shared text (for example an accessibility or academic integrity statement) goes on every syllabus, "
            "so faculty don't copy it by hand.",
            reverse("admin:syllabrary_sharedsection_changelist"),
            "Open shared sections",
        ),
        Step(
            "schedule",
            "Connect the course schedule",
            terms > 0,
            f"{terms} term{'s' if terms != 1 else ''} imported."
            + ("" if sync_on else " No live connection yet: connect your SIS so the schedule updates every night.")
            if terms
            else "Terms, courses, sections and instructors come in every night from your student information "
            "system (a read-only view campus IT provides, or Banner class search). Until that is set up, or "
            "for a one-off, you can upload CSV files.",
            reverse("syllabrary:schedule_sync" if sync_on else "syllabrary:import_schedule"),
            "Open Schedule sync" if sync_on else "Connect the schedule",
        ),
        Step(
            "logins",
            "Let instructors sign in",
            logins > 0 or settings.SSO_ENABLED,
            "Campus single sign-on is on."
            if settings.SSO_ENABLED
            else f"{logins} instructor{'s' if logins != 1 else ''} can sign in."
            if logins
            else "Turn on campus single sign-on, or create logins for instructors in the admin "
            "(select instructors, then the “Create logins” action).",
            reverse("admin:syllabrary_instructor_changelist"),
            "Open instructors",
        ),
        Step(
            "lms",
            "Connect your LMS",
            platforms > 0 or site.lms_setup_skipped,
            f"{platforms} LMS connection{'s' if platforms != 1 else ''} registered."
            if platforms
            else "Skipped. Faculty can still paste each syllabus link into their course."
            if site.lms_setup_skipped
            else "Optional. With an LTI connection, a course's syllabus opens right inside the LMS.",
            reverse("lti:setup"),
            "Open LMS setup",
            optional=True,
        ),
    ]


def progress() -> dict:
    items = steps()
    done = sum(1 for s in items if s.done)
    return {"steps": items, "done": done, "total": len(items), "complete": done == len(items)}
