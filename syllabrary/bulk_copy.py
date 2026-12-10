"""Copy all of an instructor's syllabi from one term into another, in one go.

The plan is worked out the same way for the preview and when the copies are
made, so what the instructor confirms is what happens:

1. Take the instructor's own teaching sections in the new term that are still
   listed in the schedule and have no syllabus yet.
2. Match each to one of the instructor's syllabi from the earlier term that
   covers the same course. When several do (say an online and an in-person
   version), prefer the one with the same delivery mode, then the same section
   number, then one the instructor owns, then the most recently updated.
3. Sections matched to the same earlier syllabus become one new syllabus
   (cross-listed sections only when they share a cross-list group), unless the
   instructor asks for one syllabus per section.

Sections with no earlier syllabus for their course are listed so the
instructor can start them from the template on My syllabi.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import access
from .models import Section, Syllabus, Term, term_order


@dataclass
class PlannedCopy:
    key: str
    source: Syllabus
    sections: list[Section]

    @property
    def course(self):
        return self.sections[0].course


@dataclass
class Plan:
    source_term: Term
    target_term: Term
    separate: bool
    copies: list[PlannedCopy] = field(default_factory=list)
    no_source: list[Section] = field(default_factory=list)
    covered: list[Section] = field(default_factory=list)

    def selected(self, keys) -> list[PlannedCopy]:
        keys = set(keys)
        return [c for c in self.copies if c.key in keys]


def _teaching(user):
    """The user's own teaching sections (as an instructor of record)."""
    if not getattr(user, "is_authenticated", False):
        return Section.objects.none()
    return Section.objects.filter(instructors__user=user).distinct()


def source_terms(user) -> list[Term]:
    """Terms the user has syllabi in, newest first."""
    ids = access.my_syllabi(user).values("term_id")
    return list(Term.objects.filter(pk__in=ids).order_by(*term_order()))


def target_terms(user) -> list[Term]:
    """Terms that have not ended where the user teaches a section with no syllabus yet, newest first."""
    ids = _teaching(user).filter(syllabi__isnull=True, listed=True).values("term_id")
    return list(Term.objects.filter(pk__in=ids).filter(Term.not_ended_q()).order_by(*term_order()))


def default_terms(user) -> tuple[Term | None, Term | None]:
    """The likeliest pair: the soonest term still waiting for syllabi that has another term
    to copy from, and the latest such term (an earlier one if there is one)."""
    sources = source_terms(user)
    for target in reversed(target_terms(user)):  # soonest first
        others = [t for t in sources if t != target]
        if not others:
            continue
        if target.start_date:
            earlier = [t for t in others if t.start_date and t.start_date < target.start_date]
            others = earlier or others
        return others[0], target
    return None, None


def available(user) -> bool:
    """Whether "Copy a whole term" has anything to offer this user."""
    sources = set(source_terms(user))
    return any(sources - {t} for t in target_terms(user))


def _score(syllabus: Syllabus, section: Section, user) -> tuple:
    own = list(syllabus.sections.all())
    return (
        any(s.modality and s.modality == section.modality for s in own),
        any(s.section_number == section.section_number for s in own),
        syllabus.owner_id == user.pk,
        syllabus.updated,
    )


def build(user, source_term: Term, target_term: Term, separate: bool = False) -> Plan:
    plan = Plan(source_term=source_term, target_term=target_term, separate=separate)
    if source_term == target_term:
        return plan
    sources = list(
        access.my_syllabi(user)
        .filter(term=source_term)
        .select_related("course", "term", "owner")
        .prefetch_related("sections__course")
    )
    by_course: dict[int, list[Syllabus]] = {}
    for syllabus in sources:
        for course_id in {syllabus.course_id, *(s.course_id for s in syllabus.sections.all())}:
            by_course.setdefault(course_id, []).append(syllabus)

    sections = (
        _teaching(user)
        .filter(term=target_term)
        .select_related("course", "term")
        .prefetch_related("syllabi")
        .order_by("course__subject", "course__number", "section_number")
    )
    groups: dict[str, PlannedCopy] = {}
    for section in sections:
        if section.syllabi.all():
            plan.covered.append(section)
            continue
        if not section.listed:
            continue
        candidates = by_course.get(section.course_id, [])
        if not candidates:
            plan.no_source.append(section)
            continue
        source = max(candidates, key=lambda s: _score(s, section, user))
        if separate:
            key = f"{source.pk}-s{section.pk}"
        else:
            key = f"{source.pk}-" + (
                f"x{section.crosslist_group}" if section.crosslist_group else f"c{section.course_id}"
            )
        if key in groups:
            groups[key].sections.append(section)
        else:
            groups[key] = PlannedCopy(key=key, source=source, sections=[section])
    plan.copies = list(groups.values())
    return plan


def term_choices(terms) -> list[tuple[str, str]]:
    return [(t.code, t.name) for t in terms]


def find_term(code: str, terms) -> Term | None:
    return next((t for t in terms if t.code == code), None)
