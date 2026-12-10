"""Save what an SIS adapter returns into the database."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from integrations.sis.base import SectionRecord, SISAdapter, SISDataError

from . import access
from . import connection_settings as conf
from .models import Course, Instructor, Section, Term

# A sync refuses to mark more than this share of a term's listed sections as no
# longer listed, unless told to (sync_sis --allow-drop, or the box on the
# schedule upload page). A file cut short or exported with the wrong filter would
# otherwise hide most of a term from the compliance dashboard.
DROP_GUARD_SHARE = 0.20
# ...but a handful of cancellations in a small term never trips it.
DROP_GUARD_MIN = 5


class SyncError(SISDataError):
    """The schedule data can't be saved as it is; nothing was saved for the term named."""


@dataclass
class SyncResult:
    terms: int = 0
    sections: int = 0
    new: int = 0
    changed: int = 0
    dropped: int = 0
    descriptions: int = 0
    outcomes: int = 0
    reassigned: int = 0
    held_back: int = 0  # sections the drop guard kept listed
    warnings: list[str] = field(default_factory=list)
    # One entry per new, changed or dropped section, for the Schedule sync page:
    # {"what": "new" | "changed" | "dropped", "term", "crn", "section", "fields": [...]}.
    changes: list[dict] = field(default_factory=list)
    term_codes: list[str] = field(default_factory=list)  # the terms whose sections were synced

    def add(self, other: SyncResult) -> None:
        for f in ("sections", "new", "changed", "dropped", "descriptions", "outcomes", "reassigned", "held_back"):
            setattr(self, f, getattr(self, f) + getattr(other, f))
        self.warnings.extend(other.warnings)
        self.changes.extend(other.changes)


# Fields that matter to students and instructors; a change to any of them is reported.
TRACKED = [
    "course_id",
    "section_number",
    "meeting_times",
    "modality",
    "credits",
    "location",
    "campus",
    "start_date",
    "end_date",
]
# Kept up to date too, but not reported as a change students need to know about.
UNTRACKED = ["title", "crosslist_group"]
# How each tracked change is named on the Schedule sync page.
FIELD_LABELS = {
    "course_id": "course",
    "section_number": "section number",
    "meeting_times": "meeting times",
    "modality": "modality",
    "credits": "credits",
    "location": "room",
    "campus": "campus",
    "start_date": "start date",
    "end_date": "end date",
}


def _change(what: str, term: Term, crn: str, label: str, fields=()) -> dict:
    return {"what": what, "term": term.code, "crn": crn, "section": label, "fields": list(fields)}


def course_titles(records) -> dict[tuple[str, str], str]:
    """The catalog title for each course in a sync.

    An explicit course_title wins. Otherwise a section title is used only when
    every section of the course has the same one, so a topics course whose
    sections each have their own title keeps its catalog title.
    """
    explicit: dict[tuple[str, str], str] = {}
    seen: dict[tuple[str, str], set[str]] = {}
    for s in records:
        key = (s.subject, s.course_number)
        if getattr(s, "course_title", ""):
            explicit.setdefault(key, s.course_title)
        seen.setdefault(key, set()).add(s.title)
    return {key: explicit.get(key) or (next(iter(t)) if len(t) == 1 else "") for key, t in seen.items()}


class DescriptionPlanner:
    """Decide which course descriptions to fetch, so a nightly sync stays short.

    New courses and courses never checked are always fetched. Courses checked
    longer ago than SIS_DESCRIPTION_REFRESH_DAYS are refreshed, at most
    SIS_DESCRIPTION_REFRESH_PER_RUN per sync, so catalog edits trickle in.
    """

    field = "description_checked"

    def __init__(self, now=None):
        self.now = now or timezone.now()
        self.stale_before = self.now - timedelta(days=conf.value("SIS_DESCRIPTION_REFRESH_DAYS"))
        self.budget = conf.value("SIS_DESCRIPTION_REFRESH_PER_RUN")
        self.checked = {
            (c.subject, c.number): getattr(c, self.field) for c in Course.objects.only("subject", "number", self.field)
        }
        self.fetched: set[tuple[str, str]] = set()

    def __call__(self, subject: str, number: str) -> bool:
        key = (subject, number)
        if key in self.fetched:
            return True
        last = self.checked.get(key)
        if last is None:
            self.fetched.add(key)
            return True
        if last < self.stale_before and self.budget > 0:
            self.budget -= 1
            self.fetched.add(key)
            return True
        return False


class OutcomesPlanner(DescriptionPlanner):
    """The same plan for course learning outcomes, tracked separately so they
    can be turned on after descriptions have already been fetched."""

    field = "outcomes_checked"


def _limit(model, name: str) -> int:
    return model._meta.get_field(name).max_length


# (record attribute, model, model field, column name in sections.csv)
LENGTHS = [
    ("crn", Section, "crn", "crn"),
    ("subject", Course, "subject", "subject"),
    ("course_number", Course, "number", "course_number"),
    ("section_number", Section, "section_number", "section_number"),
    ("title", Course, "title", "title"),
    ("meeting_times", Section, "meeting_times", "meeting_times"),
    ("modality", Section, "modality", "modality"),
    ("credits", Section, "credits", "credits"),
    ("location", Section, "location", "location"),
    ("campus", Section, "campus", "campus"),
]


def _where(record: SectionRecord) -> str:
    if record.source_row:
        return f"sections.csv row {record.source_row}"
    return f"Section CRN {record.crn or '(blank)'} in term {record.term_code}"


def check_records(records: list[SectionRecord]) -> None:
    """Refuse data the database can't hold, with messages that name the row and column."""
    problems = []
    first_seen: dict[str, SectionRecord] = {}
    for r in records:
        where = _where(r)
        for attr, column in (("crn", "crn"), ("subject", "subject"), ("course_number", "course_number")):
            if not getattr(r, attr):
                problems.append(f"{where}: the {column} column is empty.")
        for attr, model, name, column in LENGTHS:
            value, most = getattr(r, attr) or "", _limit(model, name)
            if len(value) > most:
                problems.append(
                    f"{where}: {column} {value[:40]!r} is {len(value)} characters long; the most is {most}."
                )
        for i in r.instructors:
            if len(i.external_id) > _limit(Instructor, "external_id") or len(i.name) > _limit(Instructor, "name"):
                problems.append(f"{where}: an instructor ID or name is too long.")
        if r.crn:
            earlier = first_seen.get(r.crn)
            if earlier is not None:
                again = f"row {earlier.source_row}" if earlier.source_row else "earlier"
                problems.append(
                    f"{where}: CRN {r.crn} appears twice in term {r.term_code} (also {again}). "
                    "Each section needs its own CRN within a term."
                )
            else:
                first_seen[r.crn] = r
    if problems:
        shown = problems[:20]
        more = f" ...and {len(problems) - 20} more." if len(problems) > 20 else ""
        raise SyncError(
            f"Nothing was saved for term {records[0].term_code}. Fix these and try again: " + " ".join(shown) + more
        )


@transaction.atomic
def sync_terms(adapter: SISAdapter, records=None) -> int:
    count = 0
    for t in adapter.list_terms() if records is None else records:
        defaults = {"name": t.name}
        # Keep dates typed in the admin when the SIS gives none (Banner's class search doesn't).
        if t.start_date:
            defaults["start_date"] = t.start_date
        if t.end_date:
            defaults["end_date"] = t.end_date
        Term.objects.update_or_create(code=t.code, defaults=defaults)
        count += 1
    return count


def sync_sections(adapter: SISAdapter, term_code: str, allow_drop: bool = False) -> SyncResult:
    """Bring one term up to date and report what changed."""
    term = Term.objects.filter(code=term_code).first()
    if term is None:
        raise SyncError(f"There is no term {term_code}. Check the code (sync_sis --list-terms shows them).")
    planner = DescriptionPlanner()
    adapter.wants_description = planner
    outcomes_planner = OutcomesPlanner()
    adapter.wants_outcomes = outcomes_planner
    records = adapter.list_sections(term_code)  # network work happens outside the transaction
    check_records(records)
    result = SyncResult()
    now = timezone.now()
    titles = course_titles(records)
    with transaction.atomic():
        existing = {
            s.crn: s for s in Section.objects.filter(term=term).select_related("course").prefetch_related("instructors")
        }
        listed = sum(1 for sec in existing.values() if sec.listed)
        seen = set()
        for s in records:
            course, _ = Course.objects.get_or_create(
                subject=s.subject,
                number=s.course_number,
                defaults={
                    "title": titles[(s.subject, s.course_number)] or s.title,
                    "description": s.description,
                    "learning_outcomes": s.learning_outcomes,
                },
            )
            # Keep catalog text current without wiping descriptions edited in the admin.
            fields = []
            title = titles[(s.subject, s.course_number)]
            if title and course.title != title:
                course.title = title
                fields.append("title")
            if s.description and course.description != s.description:
                course.description = s.description
                fields.append("description")
            if s.learning_outcomes and course.learning_outcomes != s.learning_outcomes:
                course.learning_outcomes = s.learning_outcomes
                fields.append("learning_outcomes")
            if (s.subject, s.course_number) in planner.fetched:
                course.description_checked = now
                fields.append("description_checked")
            if (s.subject, s.course_number) in outcomes_planner.fetched:
                course.outcomes_checked = now
                fields.append("outcomes_checked")
            if fields:
                course.save(update_fields=fields)

            instructors = []
            for i in s.instructors:
                defaults = {"name": i.name}
                if i.email:  # keep an email added by hand or by import_instructor_emails
                    defaults["email"] = i.email
                inst, _ = Instructor.objects.update_or_create(external_id=i.external_id, defaults=defaults)
                instructors.append(inst)

            values = {
                "course_id": course.pk,
                "section_number": s.section_number,
                "meeting_times": s.meeting_times,
                "modality": s.modality,
                "credits": s.credits,
                "location": s.location,
                "campus": s.campus,
                "start_date": s.start_date,
                "end_date": s.end_date,
                "title": s.title,
                "crosslist_group": getattr(s, "crosslist_group", ""),
            }
            section = existing.get(s.crn)
            new_teachers = False
            label = f"{s.subject} {s.course_number}-{s.section_number}"
            if section is None:
                section = Section.objects.create(term=term, crn=s.crn, listed=True, **values)
                existing[s.crn] = section  # a repeated CRN updates this section instead of failing
                result.new += 1
                result.changes.append(_change("new", term, s.crn, label))
            else:
                differ = [FIELD_LABELS[f] for f in TRACKED if getattr(section, f) != values[f]]
                new_teachers = {i.pk for i in section.instructors.all()} != {i.pk for i in instructors}
                if new_teachers:
                    differ.append("instructor")
                moved = bool(differ)
                if moved or not section.listed or any(getattr(section, f) != values[f] for f in UNTRACKED):
                    for f, v in values.items():
                        setattr(section, f, v)
                    section.listed = True
                    if moved:
                        section.sis_changed = now
                        result.changed += 1
                        result.changes.append(_change("changed", term, s.crn, label, differ))
                    section.save()
            section.instructors.set(instructors)
            if new_teachers:
                # Ownership follows the instructor of record (when the new one can sign in).
                for syllabus in section.syllabi.all():
                    result.reassigned += access.follow_instructor_of_record(syllabus)
            seen.add(s.crn)
            result.sections += 1
        gone = [crn for crn, sec in existing.items() if crn not in seen and sec.listed]
        risky = gone and (not records or (len(gone) > DROP_GUARD_MIN and len(gone) > DROP_GUARD_SHARE * listed))
        if risky and not allow_drop:
            result.held_back = len(gone)
            what = (
                "has no sections in the new data" if not records else f"is missing {len(gone)} of its {listed} sections"
            )
            result.warnings.append(
                f"Term {term.code} ({term.name}) {what}, so none were marked as no longer listed. "
                "If the SIS really dropped them, sync again with --allow-drop (or tick 'Mark missing sections "
                "as no longer listed' when uploading the files). Otherwise check the export."
            )
        else:
            result.dropped = Section.objects.filter(term=term, crn__in=gone).update(listed=False, sis_changed=now)
            for crn in gone:
                sec = existing[crn]
                result.changes.append(
                    _change("dropped", term, crn, f"{sec.course.subject} {sec.course.number}-{sec.section_number}")
                )
    result.descriptions = len(planner.fetched)
    result.outcomes = len(outcomes_planner.fetched)
    return result


def default_term_codes(adapter: SISAdapter, offered: list[str]) -> list[str]:
    """The terms a sync updates when no --term is given.

    SIS_SYNC_TERMS, if set. Otherwise every term in a file export (the files
    say which terms they cover), or for a live SIS every term it offers that
    has not ended, so archived terms are left alone.
    """
    configured = list(conf.value("SIS_SYNC_TERMS") or [])
    if configured:
        return configured
    if adapter.complete_export:
        return offered
    open_codes = set(Term.objects.filter(Term.not_ended_q()).values_list("code", flat=True))
    return [c for c in offered if c in open_codes]


def sync(adapter: SISAdapter, term_codes: list[str] | None = None, allow_drop: bool = False) -> SyncResult:
    """Save terms and sections from the adapter.

    Only terms the adapter returns are touched: a CSV export that holds one
    term leaves every other term's sections alone.
    """
    offered = adapter.list_terms()
    if adapter.complete_export:
        # Files are cheap to read: check every term before saving anything, so a
        # mistake in the file leaves the database exactly as it was.
        codes = term_codes or default_term_codes(adapter, [t.code for t in offered])
        for code in codes:
            check_records(adapter.list_sections(code))
    result = SyncResult(terms=sync_terms(adapter, offered))
    if not adapter.complete_export:
        codes = term_codes or default_term_codes(adapter, [t.code for t in offered])
    result.term_codes = list(codes)
    for code in codes:
        result.add(sync_sections(adapter, code, allow_drop=allow_drop))
    return result
