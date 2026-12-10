"""Ellucian Ethos adapter (Banner and Colleague). PLANNED, NOT USABLE YET.

The registry refuses SIS_ADAPTER=ethos with an explanation; this class is
the starting point for the real adapter.

Ethos exposes schedule data as REST resources, including `academic-periods`,
`courses`, `sections`, `section-instructors`, `instructional-events` and
`persons`. Access needs an Ethos application and API key issued by campus IT.

Not implemented yet: the exact resource versions and field mappings must be
confirmed against Ellucian's documentation (customer login required) and a test
tenant. Until then, use the CSV adapter with a scheduled Banner export.
"""

from __future__ import annotations

from django.conf import settings

from .base import SectionRecord, SISAdapter, TermRecord


class EthosAdapter(SISAdapter):
    name = "ethos"

    def __init__(self, api_key: str | None = None, base_url: str | None = None, **options):
        super().__init__(**options)
        self.api_key = api_key or settings.ETHOS_API_KEY
        self.base_url = base_url or settings.ETHOS_BASE_URL

    def list_terms(self) -> list[TermRecord]:
        # TODO: exchange api_key for a token (POST {base_url}/auth), then GET academic-periods.
        raise NotImplementedError("The Ethos adapter is not implemented yet. Use SIS_ADAPTER=csv.")

    def list_sections(self, term_code: str) -> list[SectionRecord]:
        # TODO: GET sections filtered by academic period, then courses, section-instructors,
        # persons and instructional-events to fill in titles, instructors and meeting times.
        raise NotImplementedError("The Ethos adapter is not implemented yet. Use SIS_ADAPTER=csv.")
