"""What Syllabrary takes from an LMS launch, and how it finds the SIS sections.

Syllabrary connects to learning management systems through LTI 1.3 only
(1EdTech retired LTI 1.0 to 2.0 in 2022). One generic LTI 1.3 tool serves
D2L Brightspace, Canvas, Blackboard and Moodle; what differs per institution is
how a launch's course maps to SIS sections, so that rule is configured per
platform registration rather than coded per LMS.
"""

from __future__ import annotations

import abc
import re
from collections.abc import Callable
from dataclasses import dataclass, field

LIS = "http://purl.imsglobal.org/vocab/lis/v2/"
# Only roles in the launched course count. Institution and system roles
# (".../institution/person#Instructor", ".../system/person#Administrator") say
# what someone is elsewhere: an LMS sends them even when that person is a
# student in this course, so they must not unlock the instructor tools here.
TEACHING_ROLES = {
    LIS + "membership#Instructor",
    LIS + "membership#Administrator",
    LIS + "membership#ContentDeveloper",
    LIS + "membership/Instructor#TeachingAssistant",
    # Short forms that some platforms still send (allowed by LTI 1.3 for context roles).
    "Instructor",
    "Administrator",
    "ContentDeveloper",
}
# The only roles whose LMS email may link to a Syllabrary login automatically,
# and only on platforms with trust_email_for_linking on. Teaching assistants and
# content developers see the instructor tools but must sign in once to link.
INSTRUCTOR_ROLES = {LIS + "membership#Instructor", "Instructor"}


@dataclass(frozen=True)
class LaunchContext:
    """The parts of an LTI 1.3 launch Syllabrary cares about."""

    issuer: str
    deployment_id: str
    context_id: str
    context_label: str = ""
    context_title: str = ""
    lis_course_section_sourcedid: str = ""
    lis_course_offering_sourcedid: str = ""
    roles: tuple[str, ...] = field(default_factory=tuple)
    custom: dict[str, str] = field(default_factory=dict)
    message_type: str = ""

    @property
    def is_instructor(self) -> bool:
        return any(r in TEACHING_ROLES for r in self.roles)

    @property
    def is_course_instructor(self) -> bool:
        """The Instructor role itself (not a teaching assistant or content developer)."""
        return any(r in INSTRUCTOR_ROLES for r in self.roles)

    def value(self, source: str) -> str:
        """A launch value by the name used in a platform's mapping_source."""
        source = source.strip()
        if source.startswith("custom:"):
            return self.custom.get(source.removeprefix("custom:"), "")
        return {
            "context_id": self.context_id,
            "context_label": self.context_label,
            "context_title": self.context_title,
            "course_section_sourcedid": self.lis_course_section_sourcedid,
            "course_offering_sourcedid": self.lis_course_offering_sourcedid,
        }.get(source, "")

    def identifiers(self) -> dict:
        """Course identifiers only (no personal details), shown to admins to set up mapping."""
        return {
            "context_id": self.context_id,
            "context_label": self.context_label,
            "context_title": self.context_title,
            "course_section_sourcedid": self.lis_course_section_sourcedid,
            "course_offering_sourcedid": self.lis_course_offering_sourcedid,
            "custom": dict(self.custom),
        }


@dataclass(frozen=True)
class SectionKey:
    term_code: str
    crn: str


class CourseMappingRule(abc.ABC):
    """Turns an LMS course into the SIS sections it represents."""

    @abc.abstractmethod
    def sections_for(self, launch: LaunchContext) -> list[SectionKey]:
        """Return matching sections, or [] to make the instructor pick manually."""


class PatternMappingRule(CourseMappingRule):
    """Find the term code and section ID (CRN) in launch values with a regular expression.

    The pattern needs a named group ``crn`` and, usually, ``term``. Every
    match counts, so a combined or cross-listed LMS course can name several
    sections. Examples: a Brightspace org unit code ``202608_12345`` in
    context_label, or a sourcedid ``2027SP.40123``.

    When the matched value holds no term (Canvas often sends only a section
    SIS ID), the term comes from ``term_source``, another launch value such as
    ``custom:term``, or failing that from ``fixed_term``. ``term_lookup`` turns
    that value (a term code or name) into a term code. Check one real launch
    first: the platform's admin page shows the identifiers the last launch carried.
    """

    def __init__(
        self,
        source: str,
        pattern: str,
        term_source: str = "",
        fixed_term: str = "",
        term_lookup: Callable[[str], str] | None = None,
    ):
        self.source = source
        self.pattern = re.compile(pattern)
        self.term_source = term_source.strip()
        self.fixed_term = fixed_term.strip()
        self.term_lookup = term_lookup or (lambda value: value.strip())

    def _default_term(self, launch: LaunchContext) -> str:
        if self.term_source:
            term = self.term_lookup(launch.value(self.term_source))
            if term:
                return term
        return self.fixed_term

    def sections_for(self, launch: LaunchContext) -> list[SectionKey]:
        if not self.source:
            return []
        keys = []
        default_term = None
        for m in self.pattern.finditer(launch.value(self.source)):
            groups = m.groupdict()
            crn = (groups.get("crn") or "").strip()
            term = (groups.get("term") or "").strip()
            if not term:
                if default_term is None:
                    default_term = self._default_term(launch)
                term = default_term
            if term and crn:
                keys.append(SectionKey(term, crn))
        return list(dict.fromkeys(keys))


class ManualMappingRule(CourseMappingRule):
    """Always ask the instructor. The fallback every institution can use."""

    def sections_for(self, launch: LaunchContext) -> list[SectionKey]:
        return []


def parse_section_param(value: str) -> list[SectionKey]:
    """Sections named in the custom parameter set by Deep Linking: 'TERM:CRN[,TERM:CRN...]'.

    Term codes and section IDs never contain ':' or ',' (the import refuses
    them), but older data might, so the section ID is taken after the last
    ':' and anything malformed is skipped rather than guessed at.
    """
    keys = []
    for part in (value or "").split(","):
        term, sep, crn = part.strip().rpartition(":")
        term, crn = term.strip(), crn.strip()
        if sep and term and crn:
            keys.append(SectionKey(term, crn))
    return list(dict.fromkeys(keys))
