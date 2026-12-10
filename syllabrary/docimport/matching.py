"""Find the sections a syllabus file belongs to.

Most institutions name syllabus files with the course and a section ID (a CRN in Banner),
for example "ENGL 1101_01_20001_Doe_Spring2027.docx". The section ID is the
reliable key; the course in the file name is used to check it. Without a
usable section ID, a file is matched by course plus instructor surname, and
only when that picks out exactly one section.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ..models import Section, Term

DEFAULT_CRN_PATTERN = r"(?<!\d)\d{5}(?!\d)"
DEFAULT_CRN_LABEL = "CRN"
# A catalog number: 3 or 4 digits and an optional letter suffix (ENGL 1101, HIST 210, BIOL 1107K, MATH 101H).
DEFAULT_COURSE_NUMBER = r"\d{3,4}[A-Za-z]{0,2}"
_SUBJECT = r"(?<![A-Za-z])(?P<subject>[A-Za-z]{2,5})[\s_\-.]*"


def course_patterns(number: str = DEFAULT_COURSE_NUMBER) -> tuple[re.Pattern, re.Pattern]:
    """(strict, loose) patterns for SUBJ NUMBER. The loose one ignores what follows the digits."""
    strict = re.compile(_SUBJECT + f"(?P<number>{number})" + r"(?![\dA-Za-z])")
    loose = re.compile(_SUBJECT + r"(?P<number>\d{3,4})(?!\d)")
    return strict, loose


def label_pattern(label: str = DEFAULT_CRN_LABEL, crn_pattern: str = DEFAULT_CRN_PATTERN) -> re.Pattern:
    """A section ID written after its label in a syllabus, e.g. "CRN: 20001" or "Class Nbr 1234"."""
    return re.compile(re.escape(label) + r"[^0-9\n]{0,12}?" + f"(?P<crn>{crn_pattern})", re.I)


_COURSE, _COURSE_LOOSE = course_patterns()


def digits(number: str) -> str:
    return re.sub(r"\D", "", number or "")


def ascii_lower(value: str) -> str:
    return unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()


@dataclass
class Match:
    sections: list[Section] = field(default_factory=list)
    file_course: tuple[str, str] | None = None
    how: str = ""
    notes: list[str] = field(default_factory=list)

    def by_course(self) -> dict[int, list[Section]]:
        groups: dict[int, list[Section]] = {}
        for s in self.sections:
            groups.setdefault(s.course_id, []).append(s)
        return groups


def course_in(text: str, subjects: set[str], patterns=None) -> tuple[str, str] | None:
    """The first SUBJ NNNN in text whose subject the term actually has."""
    for pattern in patterns or (_COURSE, _COURSE_LOOSE):
        for m in pattern.finditer(text or ""):
            subject = m.group("subject").upper()
            if subject in subjects:
                return subject, m.group("number").upper()
    return None


def courses_in(text: str, subjects: set[str], loose=None) -> list[tuple[str, str]]:
    """Every SUBJ NNNN in text (cross-listed files name two courses)."""
    found = []
    for m in (loose or _COURSE_LOOSE).finditer(text or ""):
        subject = m.group("subject").upper()
        if subject in subjects and (subject, m.group("number")) not in found:
            found.append((subject, m.group("number")))
    return found


class Matcher:
    def __init__(
        self,
        term: Term,
        crn_pattern: str = DEFAULT_CRN_PATTERN,
        course_pattern: str = DEFAULT_COURSE_NUMBER,
        crn_label: str = DEFAULT_CRN_LABEL,
    ):
        self.term = term
        self.crn_re = re.compile(crn_pattern)
        self.label_re = label_pattern(crn_label or DEFAULT_CRN_LABEL, crn_pattern)
        self.patterns = course_patterns(course_pattern or DEFAULT_COURSE_NUMBER)
        sections = Section.objects.filter(term=term).select_related("course").prefetch_related("instructors")
        self.by_crn = {s.crn: s for s in sections}
        self.subjects = {s.course.subject.upper() for s in self.by_crn.values()}

    def course_in(self, text: str) -> tuple[str, str] | None:
        return course_in(text, self.subjects, self.patterns)

    def sections_of(self, subject: str, number: str) -> list[Section]:
        return [
            s
            for s in self.by_crn.values()
            if s.course.subject.upper() == subject and digits(s.course.number) == digits(number)
        ]

    def match(self, filename: str, text: str = "") -> Match:
        result = Match()
        stem = filename.rsplit(".", 1)[0]
        result.file_course = self.course_in(stem) or self.course_in(text[:600])

        candidates = list(dict.fromkeys(m.group(0) for m in self.crn_re.finditer(stem)))
        how = "section ID in file name"
        if not candidates:
            candidates = list(dict.fromkeys(m.group("crn") for m in self.label_re.finditer(text[:3000])))
            how = "section ID in the text"
        found, unknown = [], []
        for crn in candidates:
            (found if crn in self.by_crn else unknown).append(crn)
        if unknown and not (result.file_course and digits(result.file_course[1]) in unknown):
            result.notes.append(f"not a section ID this term: {', '.join(unknown)}")

        if result.file_course and found:
            named = courses_in(stem, self.subjects, self.patterns[1]) or [result.file_course]
            keep = []
            for crn in found:
                s = self.by_crn[crn]
                if any(
                    s.course.subject.upper() == subj and digits(s.course.number) == digits(num) for subj, num in named
                ):
                    keep.append(crn)
                else:
                    subject, number = result.file_course
                    result.notes.append(
                        f"{crn} is {s.course.subject} {s.course.number}, not {subject} {number}; left out"
                    )
            found = keep
        if found:
            result.sections = [self.by_crn[c] for c in found]
            result.how = how
            return result

        # No usable section ID: course plus instructor surname.
        if not result.file_course:
            result.notes.append("no course or section ID found in the file name")
            return result
        subject, number = result.file_course
        options = self.sections_of(subject, number)
        if not options:
            result.notes.append(f"{subject} {number} has no sections in {self.term.name}")
            return result
        if len(options) == 1:
            result.sections, result.how = options, "course (its only section)"
            return result
        words = {w for w in re.split(r"[^a-z]+", ascii_lower(stem)) if len(w) >= 3}
        hits = []
        for s in options:
            surnames = {ascii_lower(i.name).split()[-1] for i in s.instructors.all() if i.name.split()}
            if any(any(w.startswith(n) or n.startswith(w) for w in words) for n in surnames if len(n) >= 3):
                hits.append(s)
        if hits and len({tuple(sorted(i.pk for i in s.instructors.all())) for s in hits}) == 1 and len(hits) == 1:
            result.sections, result.how = hits, "course and instructor name"
            return result
        if hits:
            result.notes.append(
                f"{subject} {number}: the instructor teaches {len(hits)} sections; add section IDs to the file name"
            )
        else:
            result.notes.append(
                f"{subject} {number} has {len(options)} sections; no section ID or instructor name to choose one"
            )
        return result
