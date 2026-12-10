"""Find the configured instructor directory source.

Built-in sources are listed here; other packages add more through the
`syllabrary.directory_sources` entry-point group (for example an LDAP or
Workday source), so they can be installed without forking this project.
"""

from __future__ import annotations

from importlib.metadata import entry_points

from django.conf import settings
from django.utils.module_loading import import_string

from .base import DirectoryError, DirectorySource

BUILTIN = {
    "csv": "integrations.directory.file_source.CSVSource",
    "json": "integrations.directory.file_source.JSONSource",
    "sql": "integrations.directory.sql_source.SQLSource",
}

# Sources that are planned but do not work yet: choosing one stops with an explanation.
PLANNED = {
    "ethos": "The Ethos source (Ellucian Ethos Integration 'persons' and 'instructors' resources) is planned, not "
    "usable yet. Until then, ask IT for a nightly CSV or a read-only database view (INSTRUCTOR_DIRECTORY_SOURCE=csv "
    "or sql), or point INSTRUCTOR_DIRECTORY_SOURCE=json at a web address that returns the directory as JSON. "
    "See docs/instructor-directory.md.",
}


def configured() -> bool:
    return bool((getattr(settings, "INSTRUCTOR_DIRECTORY_SOURCE", "") or "").strip())


def refresh_enabled() -> bool:
    """A source is set up and the automatic refresh is on (INSTRUCTOR_DIRECTORY_ENABLED)."""
    from syllabrary import connection_settings as conf

    return configured() and bool(conf.value("INSTRUCTOR_DIRECTORY_ENABLED"))


def available_sources() -> dict[str, str]:
    found = dict(BUILTIN)
    for ep in entry_points(group="syllabrary.directory_sources"):
        found.setdefault(ep.name, ep.value.replace(":", "."))
    return found


def get_source(name: str | None = None, **options) -> DirectorySource:
    name = (name or settings.INSTRUCTOR_DIRECTORY_SOURCE or "").strip().lower()
    if not name:
        raise DirectoryError(
            "No instructor directory is set up. Set INSTRUCTOR_DIRECTORY_SOURCE (see docs/instructor-directory.md)."
        )
    sources = available_sources()
    if name in PLANNED and name not in sources:
        raise DirectoryError(PLANNED[name])
    if name not in sources:
        raise DirectoryError(f"Unknown INSTRUCTOR_DIRECTORY_SOURCE {name!r}. Available: {', '.join(sorted(sources))}.")
    return import_string(sources[name])(**options)
