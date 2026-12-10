"""Comparing published syllabus versions, and republishing after shared text changes.

Every publish stores a version (see Syllabus.publish). The public version
history shows, for each version, which sections changed and the lines added
and removed, so anyone (a student, a department, the system office) can see
whether and how a syllabus changed during the term.
"""

from __future__ import annotations

import difflib
import html as html_lib
import logging
import re
import threading
from dataclasses import dataclass, field

from django.db import connection, transaction
from django.db.models import Prefetch, Q
from django.utils import timezone

from . import richtext

_BREAK = re.compile(r"<(br|/p|/h[1-6]|/li|/tr|/caption|/blockquote)\b[^>]*>", re.I)
_CELL = re.compile(r"</t[dh]>", re.I)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"[ \t ]+")


def plain_lines(part: dict) -> list[str]:
    """A stored part's text as plain lines, for comparing versions."""
    text = part.get("text", "") or ""
    if part.get("formatted"):
        text = richtext.clean(text)
        text = _CELL.sub(" | ", text)
        text = _BREAK.sub("\n", text)
        text = html_lib.unescape(_TAG.sub("", text))
    lines = (_SPACE.sub(" ", line).strip(" |") for line in text.splitlines())
    return [line for line in lines if line]


def _section_lines(block: dict) -> list[str]:
    lines = []
    for part in block.get("parts", []):
        lines.extend(plain_lines(part))
    return lines


@dataclass
class SectionChange:
    title: str
    kind: str  # "added", "removed" or "changed"
    lines: list[tuple[str, str]] = field(default_factory=list)  # ("added" | "removed", text)


def compare(
    old_blocks: list[dict] | None, new_blocks: list[dict], include_private: bool = False
) -> list[SectionChange]:
    """The sections that differ between two versions, in the new version's order."""

    def visible(blocks):
        return {b["key"]: b for b in blocks or [] if b.get("public", True) or include_private}

    old, new = visible(old_blocks), visible(new_blocks)
    changes = []
    order = list(new) + [k for k in old if k not in new]
    for key in order:
        before = _section_lines(old[key]) if key in old else []
        after = _section_lines(new[key]) if key in new else []
        if before == after:
            continue
        title = (new.get(key) or old.get(key))["title"]
        if not before:
            changes.append(SectionChange(title, "added", [("added", line) for line in after]))
        elif not after:
            changes.append(SectionChange(title, "removed", [("removed", line) for line in before]))
        else:
            lines = []
            matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
            for op, a1, a2, b1, b2 in matcher.get_opcodes():
                if op in ("replace", "delete"):
                    lines.extend(("removed", line) for line in before[a1:a2])
                if op in ("replace", "insert"):
                    lines.extend(("added", line) for line in after[b1:b2])
            changes.append(SectionChange(title, "changed", lines))
    return changes


# --- Shared text changes ----------------------------------------------------------

SHARED_TEXT_NOTE = "Institution, college or department text updated."

# A change that touches more published syllabi than this is not republished while
# the administrator waits: it is recorded (SiteSettings.shared_text_pending) and
# `python manage.py republish_shared_text` does it. Below it, it happens on save.
INLINE_LIMIT = 200

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Scope:
    """Which published syllabi a change can affect. None means "any"."""

    templates: frozenset[int] | None = None
    subjects: frozenset[str] | None = None


EVERYTHING = Scope()


def affected_syllabi(scopes: list[Scope] | None = None, include_ended: bool = False):
    """Published syllabi in the given scopes, in terms that have not ended (unless include_ended).

    Syllabi for ended terms keep the wording they were published with: they are the archive.
    """
    from .models import Syllabus, Term

    qs = Syllabus.objects.filter(status=Syllabus.Status.PUBLISHED)
    if not include_ended:
        qs = qs.filter(Term.not_ended_q("term__"))
    if scopes is not None and EVERYTHING not in scopes:
        condition = None
        for sc in scopes:
            c = Q()
            if sc.templates is not None:
                c &= Q(template_id__in=sc.templates)
            if sc.subjects is not None:
                c &= Q(course__subject__in=sc.subjects)
            condition = c if condition is None else condition | c
        qs = qs.filter(condition) if condition is not None else qs.none()
    return qs


def republish_for_shared_text(scopes: list[Scope] | None = None, include_ended: bool = False) -> int:
    """Give each affected published syllabus whose shared or template text changed a new version.

    The instructor's own text comes from their current version, so changes
    they have not published (or that wait for review) stay unpublished.
    Departments and shared text are loaded once for the whole run.
    Returns the number of new versions.
    """
    from .models import SharedTextIndex, SyllabusVersion

    index = SharedTextIndex()
    pks = list(affected_syllabi(scopes, include_ended).order_by("pk").values_list("pk", flat=True))
    made = 0
    for start in range(0, len(pks), 200):
        batch = (
            affected_syllabi(None, include_ended=True)
            .filter(pk__in=pks[start : start + 200])
            .select_related("course", "template", "term")
            .prefetch_related(
                "template__sections",
                Prefetch("versions", queryset=SyllabusVersion.objects.order_by("-number"), to_attr="newest_first"),
            )
        )
        for syllabus in batch:
            syllabus.use_shared_text(index)
            current = syllabus.newest_first[0] if syllabus.newest_first else syllabus.current_version()
            if current is None:
                continue
            if syllabus.snapshot(current.content) == current.blocks:
                continue
            with transaction.atomic():
                pending = (syllabus.content, syllabus.revision_submitted_at, syllabus.change_note)
                version = syllabus.publish(note=SHARED_TEXT_NOTE, content=current.content)
                # publish() clears a pending review; keep the instructor's own pending changes.
                syllabus.content, syllabus.revision_submitted_at, syllabus.change_note = pending
                syllabus.save(update_fields=["content", "revision_submitted_at", "change_note"])
            made += bool(version)
    return made


class _Refresh:
    """The republish run waiting for the current transaction to commit, with the scopes
    of every change saved in it. If the transaction rolls back, Django drops it."""

    def __init__(self):
        self.scopes: list[Scope] = []

    def __call__(self) -> None:
        from .models import SiteSettings

        if not self.scopes:
            return
        count = affected_syllabi(self.scopes).count()
        if count > INLINE_LIMIT:
            SiteSettings.objects.get_or_create(pk=1)
            SiteSettings.objects.filter(pk=1).update(shared_text_pending=timezone.now())
            _deferred.count = count
            logger.warning(
                "Shared syllabus text changed for %s published syllabi; run 'manage.py republish_shared_text'.",
                count,
            )
            return
        republish_for_shared_text(self.scopes)


class _Deferred(threading.local):
    count = 0  # syllabi the last change in this thread left for republish_shared_text


_deferred = _Deferred()


def pending_refresh() -> _Refresh | None:
    """The run scheduled for this transaction's commit, if any."""
    return next((entry[1] for entry in connection.run_on_commit if isinstance(entry[1], _Refresh)), None)


def schedule_shared_text_refresh(scope: Scope = EVERYTHING) -> None:
    """Republish the syllabi in ``scope`` once, after the current transaction commits.

    Several changes saved together (a template with many sections) share one run.
    """
    run = pending_refresh()
    if run is None:
        run = _Refresh()
        run.scopes.append(scope)
        transaction.on_commit(run)
    else:
        run.scopes.append(scope)


def take_deferred() -> int:
    """How many syllabi the last change in this thread left for republish_shared_text (and reset it)."""
    count, _deferred.count = _deferred.count, 0
    return count


# --- What a saved or deleted object can affect ---------------------------------------


def _department_subjects(department_ids=(), college_ids=()) -> set[str]:
    """Every subject with a course in these departments or colleges (including single courses moved there)."""
    from .models import CourseDepartment, Department

    subjects: set[str] = set()
    q = Q(pk__in=[d for d in department_ids if d]) | Q(college_id__in=[c for c in college_ids if c])
    ids = []
    for d in Department.objects.filter(q):
        subjects.update(d.subject_list())
        ids.append(d.pk)
    subjects.update(CourseDepartment.objects.filter(department_id__in=ids).values_list("subject", flat=True))
    return subjects


def remember_old(instance) -> None:
    """Called before save: keep the stored values, so the change can be scoped."""
    if instance.pk:
        instance._syllabrary_old = type(instance).objects.filter(pk=instance.pk).first()


def scope_for(instance, deleted: bool = False) -> Scope | None:
    """The syllabi a saved or deleted object can affect, or None when it affects none."""
    from .models import CourseDepartment, Department, SharedSection, TemplateSection

    old = getattr(instance, "_syllabrary_old", None)
    if isinstance(instance, TemplateSection):
        return Scope(templates=frozenset({instance.template_id}))
    if isinstance(instance, CourseDepartment):
        # One course moved between departments: only that subject's syllabi can change.
        if old is not None and not deleted and old.department_id == instance.department_id:
            return None
        return Scope(subjects=frozenset({instance.subject} | ({old.subject} if old is not None else set())))
    if isinstance(instance, Department):
        subjects = set(instance.subject_list())
        if old is not None and not deleted:
            same = set(old.subject_list()) == subjects and old.college_id == instance.college_id
            if same and old.active == instance.active:
                return None  # a new name or new chairs: no syllabus text changes
            subjects |= set(old.subject_list())
            if old.active != instance.active or old.college_id != instance.college_id:
                subjects |= set(CourseDepartment.objects.filter(department=instance).values_list("subject", flat=True))
        elif old is None and not deleted and not instance.college_id:
            return None  # a new department with no college has no shared text yet
        return Scope(subjects=frozenset(subjects))
    if isinstance(instance, SharedSection):
        versions = [instance] + ([old] if old is not None else [])
        keys = {v.section_key for v in versions}
        templates = frozenset(TemplateSection.objects.filter(key__in=keys).values_list("template_id", flat=True))
        if any(not v.college_id and not v.department_id for v in versions):
            return Scope(templates=templates)
        subjects = _department_subjects([v.department_id for v in versions], [v.college_id for v in versions])
        return Scope(templates=templates, subjects=frozenset(subjects))
    return EVERYTHING
