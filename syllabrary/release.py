"""Which release of Syllabrary this is, and which environment it runs in.

The version comes from pyproject.toml. A published container image also
carries the commit it was built from (SYLLABRARY_BUILD, set when the image is
built), so the Site check page and ``manage.py smoke_test`` can say exactly
what is running.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings

ROOT = Path(__file__).resolve().parent.parent
ENVIRONMENTS = ("production", "test", "development")


@lru_cache(maxsize=1)
def version() -> str:
    try:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    return match.group(1) if match else "unknown"


def build() -> str:
    """The commit and date a published image was built from, or empty."""
    return os.environ.get("SYLLABRARY_BUILD", "").strip()


def describe() -> str:
    b = build()
    return f"{version()} ({b})" if b else version()


def environment() -> str:
    return settings.SYLLABRARY_ENVIRONMENT


def is_production() -> bool:
    return environment() == "production"
