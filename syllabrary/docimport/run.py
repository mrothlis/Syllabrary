"""Import a folder of existing syllabus files as Syllabrary syllabi.

For each file: read it, check it for data that must not be imported, find its
sections, sort its text into the template's sections, and (unless this is a
dry run) create a draft syllabus, or publish it with --publish. Every file
gets one line in the report, which names headings and counts but never copies
syllabus text, so the report is safe to share.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import transaction

from .. import richtext
from ..accounts import create_login
from ..models import Instructor, SharedSection, Syllabus, SyllabusTemplate, Term
from .extract import SUPPORTED, UnreadableFile, read_blocks
from .mapping import SIS, Aliases, Chunk, chunk_text, contained, split, to_html, to_lines
from .matching import DEFAULT_COURSE_NUMBER, DEFAULT_CRN_LABEL, DEFAULT_CRN_PATTERN, Matcher, ascii_lower, digits

# Data that must never be imported. A hit skips the whole file.
DEFAULT_SENSITIVE = {
    "Social Security number": r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b",
    "SSN label": r"\b(SSN|social security (number|no\.?))\s*[:#]",
}
SHARED_MATCH = 0.85  # share of a part's words found in shared text for it to count as a copy
_COPY = re.compile(r"[ _-]*(\(\d+\)|copy|\d)$", re.I)


@dataclass
class FileResult:
    file: str
    outcome: str = ""
    course: str = ""
    section_ids: str = ""
    matched_by: str = ""
    owner: str = ""
    checks: list[str] = field(default_factory=list)
    filled: list[str] = field(default_factory=list)
    fallback: list[str] = field(default_factory=list)
    shared_dropped: list[str] = field(default_factory=list)
    sis_dropped: list[str] = field(default_factory=list)
    missing_required: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    syllabi: list[str] = field(default_factory=list)

    COLUMNS = [
        "file",
        "outcome",
        "course",
        "section_ids",
        "matched_by",
        "owner",
        "checks",
        "filled",
        "fallback",
        "shared_dropped",
        "sis_dropped",
        "missing_required",
        "notes",
        "syllabi",
    ]

    def row(self) -> dict:
        return {c: "; ".join(v) if isinstance(v := getattr(self, c), list) else v for c in self.COLUMNS}


@dataclass
class Options:
    term: Term
    template: SyllabusTemplate
    owner: object | None = None  # fallback user when no instructor has a login
    commit: bool = False
    publish: bool = False
    replace: bool = False
    fallback_key: str | None = "additional_policies"
    aliases: Aliases | None = None
    crn_pattern: str = DEFAULT_CRN_PATTERN
    course_pattern: str = DEFAULT_COURSE_NUMBER
    crn_label: str = DEFAULT_CRN_LABEL
    sensitive: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SENSITIVE))
    create_logins: bool = False  # give the SIS instructor a login (and the syllabus) when they have none
    description_from: str = "catalog"  # "catalog": the SIS course description; "file": the file's own text


def find_files(folder: Path) -> list[Path]:
    files = [p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(("~$", "."))]
    return sorted(files, key=_priority)


def _priority(path: Path):
    """Process the best copy of a syllabus first: originals before "(1)" copies, Word before PDF."""
    stem = path.stem
    is_copy = bool(re.search(r"\(\d+\)$", stem)) or stem.lower().endswith((".docx", ".doc"))
    kind = {".docx": 0, ".pdf": 1}.get(path.suffix.lower(), 2)
    return (is_copy, kind, path.name.lower())


class Importer:
    def __init__(self, options: Options):
        self.o = options
        self.aliases = options.aliases or Aliases.load()
        self.matcher = Matcher(options.term, options.crn_pattern, options.course_pattern, options.crn_label)
        self.template_sections = {s.key: s for s in options.template.sections.all()}
        self.claimed: dict[int, str] = {}  # section pk -> file that took it
        self.shared_texts = self._shared_texts()
        self.sensitive = {name: re.compile(p, re.I) for name, p in options.sensitive.items()}
        # Every named instructor's full-name spellings, to spot a file that names someone else.
        self.people = {i.name: _spellings(i.name) for i in Instructor.objects.all() if not _is_tba(i.name)}

    def _shared_texts(self) -> list[tuple[str, str]]:
        texts = [(s.title, s.boilerplate) for s in self.template_sections.values() if s.locked and s.boilerplate]
        texts += [(b.name, b.text) for b in SharedSection.objects.filter(active=True, mode=SharedSection.Mode.LOCKED)]
        return texts

    # ---------------------------------------------------------------------------

    def run(self, files: list[Path]) -> list[FileResult]:
        return [self.import_file(f) for f in files]

    def import_file(self, path: Path) -> FileResult:
        r = FileResult(file=str(path))
        if path.suffix.lower() not in SUPPORTED:
            r.outcome = "unreadable"
            r.notes.append(f"{path.suffix or 'no extension'} files aren't supported; save as .docx or .pdf")
            return r
        try:
            blocks = read_blocks(path)
        except UnreadableFile as e:
            r.outcome, r.notes = "unreadable", [str(e)]
            return r
        text = "\n".join(b.plain() for b in blocks)

        hits = [name for name, pattern in self.sensitive.items() if pattern.search(text)]
        if hits:
            r.outcome = "skipped: sensitive data"
            r.notes.append(f"possible {', '.join(hits)}; not imported, check the file by hand")
            return r

        match = self.matcher.match(path.name, text)
        r.notes += match.notes
        r.matched_by = match.how
        if not match.sections:
            r.outcome = "unmatched"
            return r

        r.checks = self._checks(path, text, match.sections)
        mapped = split(blocks, self.aliases)
        content = self._content(mapped.chunks, r)
        if not content:
            r.outcome = "unmatched"
            r.notes.append("no text could be sorted into the template")
            return r

        made = []
        for sections in match.by_course().values():
            course = sections[0].course
            label = f"{course.subject} {course.number}"
            r.course = "; ".join(filter(None, [r.course, label]))
            free = []
            for s in sections:
                if s.pk in self.claimed:
                    r.notes.append(f"{s.crn} already taken by {Path(self.claimed[s.pk]).name}")
                elif not self.o.replace and Syllabus.objects.filter(term=self.o.term, sections=s).exists():
                    r.notes.append(f"{s.crn} already has a syllabus")
                elif Syllabus.objects.filter(term=self.o.term, sections=s, versions__isnull=False).exists():
                    # --replace never deletes a published syllabus: its versions are the public archive.
                    r.notes.append(
                        f"{s.crn} already has a published syllabus; --replace only replaces drafts that were "
                        "never published (edit or unpublish the published one instead)"
                    )
                else:
                    free.append(s)
            r.section_ids = "; ".join(filter(None, [r.section_ids, ", ".join(s.crn for s in free)]))
            if not free:
                continue
            owner = self._owner(free)
            if owner is None:
                r.notes.append(f"{label}: no instructor has a login and no --owner was given")
                continue
            r.owner = owner.get_username()
            for s in free:
                self.claimed[s.pk] = str(path)
            made.append((free, owner))

        if not made:
            r.outcome = (
                "skipped: duplicate" if any("taken by" in n or "already has" in n for n in r.notes) else "skipped"
            )
            return r
        first = made[0][0][0]
        draft = Syllabus(
            course=first.course,
            term=self.o.term,
            template=self.o.template,
            content=self._with_description(content, first.course),
        )
        r.missing_required = [s.title for s in draft.missing_required()]
        if not self.o.commit:
            r.outcome = "would import"
            return r
        with transaction.atomic():
            for sections, owner in made:
                syllabus = self._save(sections, owner, content, path)
                r.syllabi.append(str(syllabus.uuid))
        r.outcome = "published" if self.o.publish else "imported as draft"
        return r

    # ---------------------------------------------------------------------------

    def _content(self, chunks: list[Chunk], r: FileResult) -> dict[str, str]:
        by_key: dict[str, list[tuple[Chunk, bool]]] = {}
        for chunk in chunks:
            if not chunk.blocks:
                continue
            if chunk.key == SIS or (chunk.key == "description" and self.o.description_from == "catalog"):
                r.sis_dropped.append(chunk.heading or "(untitled)")  # comes from the SIS instead
                continue
            body = chunk_text(chunk)
            copy_of = next(
                (name for name, shared in self.shared_texts if contained(body, shared) >= SHARED_MATCH), None
            )
            if copy_of:
                r.shared_dropped.append(chunk.heading or copy_of)
                continue
            key, moved = chunk.key, False
            if key not in self.template_sections or self.template_sections[key].locked:
                if (
                    self.o.fallback_key in self.template_sections
                    and not self.template_sections[self.o.fallback_key].locked
                ):
                    key, moved = self.o.fallback_key, True
                    r.fallback.append(chunk.heading or "(untitled)")
                else:
                    r.notes.append(f"not imported: {chunk.heading or '(untitled)'}")
                    continue
            by_key.setdefault(key, []).append((chunk, moved))

        content = {}
        for key, parts in by_key.items():
            section = self.template_sections[key]
            if section.formatted:
                value = "".join(to_html(c.blocks, c.heading if moved else "") for c, moved in parts)
                value = richtext.clean(value)
            else:
                value = "\n".join(filter(None, (to_lines(c.blocks) for c, _ in parts)))
            if not richtext.is_blank(value):
                content[key] = value
                r.filled.append(section.title)
        return content

    def _with_description(self, content: dict, course) -> dict:
        """The catalog description, unless the file's own is kept and has one."""
        content = dict(content)
        if self.o.description_from == "catalog":
            content.pop("description", None)
        if richtext.is_blank(content.get("description", "")) and course.description:
            content["description"] = course.description
        return content

    def _owner(self, sections):
        """The SIS instructor's login; with create_logins, a new one; else the fallback owner."""
        ids = [i.pk for s in sections for i in s.instructors.all() if not _is_tba(i.name)]
        found = {i.pk: i for i in Instructor.objects.filter(pk__in=ids).select_related("user")}  # fresh: logins change
        instructors = [found[pk] for pk in dict.fromkeys(ids)]
        for i in instructors:
            if i.user_id:
                return i.user
        if self.o.create_logins and instructors:
            if self.o.commit:
                create_login(instructors[0])
                return instructors[0].user
            return get_user_model()(username=f"(new login for {instructors[0].name})")
        return self.o.owner

    def _checks(self, path: Path, text: str, sections) -> list[str]:
        """Cross-check the file against the SIS: its course and its instructor. Never changes the match."""
        notes = []
        courses = {(x.course.subject.upper(), digits(x.course.number)) for x in sections}
        named = self.matcher.course_in(text[:1500])
        if named and (named[0], digits(named[1])) not in courses:
            notes.append(f"course mismatch: text names {named[0]} {named[1]}")
        names = {i.name for x in sections for i in x.instructors.all() if not _is_tba(i.name)}
        if not names:
            return notes + ["no named instructor in the SIS"]
        haystack = " " + re.sub(r"[^a-z]+", " ", ascii_lower(path.stem + " " + text[:3000])) + " "
        surnames = {_parts(n)[1] for n in names}
        if any(f" {n} " in haystack for n in surnames if n):  # file names often carry only the surname
            return notes + ["instructor matches"]
        others = sorted(
            n
            for n, spellings in self.people.items()
            if n not in names and any(f" {sp} " in haystack for sp in spellings)
        )
        if others:
            return notes + [
                f"instructor mismatch: file names {', '.join(others[:3])}; SIS has {', '.join(sorted(names))}"
            ]
        return notes + ["instructor not named in the file"]

    def _save(self, sections, owner, content, path: Path) -> Syllabus:
        first = sections[0]
        if self.o.replace:
            # Only drafts that were never published; published ones were skipped above.
            Syllabus.objects.filter(term=self.o.term, sections__in=sections, versions__isnull=True).distinct().delete()
        syllabus = Syllabus(
            course=first.course,
            term=first.term,
            template=self.o.template,
            owner=owner,
            content=self._with_description(content, first.course),
        )
        syllabus.apply_starting_text()
        syllabus.save()
        syllabus.sections.set(sections)
        if self.o.publish:
            syllabus.publish(note=f"Imported from {path.name}")
        return syllabus


def _is_tba(name: str) -> bool:
    return bool(re.fullmatch(r"(tba|tbd|staff|instructor|faculty|[ ,])+", ascii_lower(name)))


def _parts(name: str) -> tuple[set[str], str]:
    """({first names, including a preferred one in parentheses}, surname), lower-case ASCII."""
    preferred = set(re.findall(r"\(([^)]*)\)", name))
    words = re.sub(r"[^a-z ]+", " ", ascii_lower(re.sub(r"\([^)]*\)", " ", name))).split()
    if not words:
        return set(), ""
    firsts = {ascii_lower(p).strip(" .") for p in preferred} | {words[0]}
    return {f for f in firsts if f}, words[-1]


def _spellings(name: str) -> set[str]:
    """'first last' and 'last first' for each first name: specific enough to avoid common words."""
    firsts, last = _parts(name)
    return {f"{f} {last}" for f in firsts} | {f"{last} {f}" for f in firsts} if last else set()


def get_owner(username: str | None):
    if not username:
        return None
    return get_user_model().objects.get(username=username)
