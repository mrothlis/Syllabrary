"""Find the configured SIS adapter.

Built-in adapters are listed here; third-party packages add more through the
`syllabrary.sis_adapters` entry-point group, so they can be installed without
forking this project.
"""

from __future__ import annotations

from importlib.metadata import entry_points

from django.conf import settings
from django.utils.module_loading import import_string

from .base import SISAdapter

BUILTIN = {
    "csv": "integrations.sis.csv_adapter.CSVAdapter",
    "banner_ssb": "integrations.sis.banner_ssb.BannerSSBAdapter",
}

# Adapters that are planned but do not work yet: choosing one stops with an explanation.
PLANNED = {
    "ethos": "The Ethos adapter (Ellucian Banner and Colleague through Ethos Integration) is planned, "
    "not usable yet. Use SIS_ADAPTER=csv with a scheduled export from your SIS instead, or banner_ssb for "
    "Banner 9 class search. See docs/sis-adapters.md.",
}


def available_adapters() -> dict[str, str]:
    found = dict(BUILTIN)
    for ep in entry_points(group="syllabrary.sis_adapters"):
        found.setdefault(ep.name, ep.value.replace(":", "."))
    return found


def get_adapter(name: str | None = None, **options) -> SISAdapter:
    name = name or settings.SIS_ADAPTER
    adapters = available_adapters()
    if name in PLANNED and adapters.get(name) in (None, "integrations.sis.ethos.EthosAdapter"):
        raise LookupError(PLANNED[name])
    if name not in adapters:
        raise LookupError(f"Unknown SIS adapter {name!r}. Available: {', '.join(sorted(adapters))}")
    return import_string(adapters[name])(**options)
