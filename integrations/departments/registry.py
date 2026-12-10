"""Find the configured department table source.

Other packages add sources through the `syllabrary.department_sources`
entry-point group, so they can be installed without forking this project.
"""

from __future__ import annotations

from importlib.metadata import entry_points

from django.conf import settings
from django.utils.module_loading import import_string

from .base import DepartmentSource, DepartmentSourceError

BUILTIN = {
    "sis": "integrations.departments.sources.SISSource",
    "csv": "integrations.departments.sources.CSVSource",
    "json": "integrations.departments.sources.JSONSource",
    "sql": "integrations.departments.sources.SQLSource",
}
OFF = {"", "off", "none", "manual"}


def source_name() -> str:
    return (getattr(settings, "DEPARTMENT_SOURCE", "sis") or "").strip().lower()


def available_sources() -> dict[str, str]:
    found = dict(BUILTIN)
    for ep in entry_points(group="syllabrary.department_sources"):
        found.setdefault(ep.name, ep.value.replace(":", "."))
    return found


def configured() -> bool:
    """A source is chosen and, for the SIS catalog, the SIS adapter can actually give departments."""
    name = source_name()
    if name in OFF:
        return False
    if name == "sis":
        try:
            return get_source().supported()
        except DepartmentSourceError:
            return False
    return True


def get_source(name: str | None = None, **options) -> DepartmentSource:
    name = (name or source_name()).strip().lower()
    if name in OFF:
        raise DepartmentSourceError(
            "No department table is set up (DEPARTMENT_SOURCE is off). Manage departments on the Departments page."
        )
    sources = available_sources()
    if name not in sources:
        raise DepartmentSourceError(f"Unknown DEPARTMENT_SOURCE {name!r}. Available: {', '.join(sorted(sources))}.")
    return import_string(sources[name])(**options)
