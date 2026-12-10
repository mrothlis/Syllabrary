"""Example SIS adapter: reads a schedule from a JSON "API".

Replace `_get()` with calls to your SIS's real API. Everything else shows the
parts every adapter needs: reading settings, turning SIS data into records,
asking before costly per-course requests, and failing with a clear message.

Settings (environment variables):

    EXAMPLE_SIS_FILE   Path to a JSON file standing in for the API (see sample.json).
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from integrations.sis.base import InstructorRecord, SectionRecord, SISAdapter, TermRecord, outcome_lines


class ExampleSISError(RuntimeError):
    """Raised with a message an administrator can act on."""


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class ExampleAdapter(SISAdapter):
    name = "example"

    def __init__(self, path: str | None = None, **options):
        super().__init__(**options)
        # Settings: an argument (handy in tests), else an environment variable.
        self.path = path or os.environ.get("EXAMPLE_SIS_FILE", "")
        if not self.path:
            raise ExampleSISError("Set EXAMPLE_SIS_FILE to the path of the example schedule file.")

    def _get(self, resource: str) -> list[dict]:
        """Stand-in for an HTTP request to the SIS. Raise, don't return [], when it fails."""
        try:
            data = json.loads(Path(self.path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ExampleSISError(f"Could not read {self.path}: {exc}") from exc
        return data.get(resource, [])

    def list_terms(self) -> list[TermRecord]:
        return [
            TermRecord(code=t["id"], name=t["title"], start_date=_date(t.get("starts")), end_date=_date(t.get("ends")))
            for t in self._get("terms")
        ]

    def list_sections(self, term_code: str) -> list[SectionRecord]:
        out = []
        for s in self._get("sections"):
            if s["term"] != term_code:
                continue
            description = ""
            # A real SIS might need one request per course for this. Ask first:
            # during a sync, Syllabrary answers False for descriptions it already has.
            if self.wants_description(s["subject"], s["number"]):
                description = s.get("description", "")
            outcomes = ""
            if self.wants_outcomes(s["subject"], s["number"]):
                outcomes = outcome_lines(s.get("outcomes", ""))
            out.append(
                SectionRecord(
                    term_code=term_code,
                    crn=str(s["id"]),
                    subject=s["subject"].upper(),
                    course_number=s["number"],
                    section_number=s["section"],
                    title=s["title"],
                    course_title=s.get("course_title", ""),
                    description=description,
                    learning_outcomes=outcomes,
                    meeting_times=s.get("meets", ""),
                    modality=s.get("mode", ""),
                    instructors=tuple(
                        InstructorRecord(external_id=i["id"], name=i["name"], email=i.get("email", ""))
                        for i in s.get("instructors", [])
                    ),
                    credits=str(s.get("credits", "")),
                    crosslist_group=s.get("crosslist", ""),
                )
            )
        return out
