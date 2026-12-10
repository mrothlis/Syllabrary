"""Local username/password accounts for instructors.

Used when campus single sign-on is not set up yet (test installs, small
colleges). With SSO, accounts are created at first sign-in instead.
"""

from __future__ import annotations

import re
import secrets

from django.contrib.auth import get_user_model

from .models import Instructor


def _unique_username(base: str) -> str:
    User = get_user_model()
    base = (base or "instructor").lower()[:140]
    name, n = base, 1
    while User.objects.filter(username=name).exists():
        n += 1
        name = f"{base}{n}"
    return name


def create_login(instructor: Instructor, password: str | None = None) -> tuple[str, str] | None:
    """Create and link a login for an instructor who has none.

    Returns (username, password), or None if the instructor already has one.
    The username is the part of their email before the @, else their SIS ID
    (or name), reduced to the characters Django allows in usernames.
    """
    if instructor.user_id:
        return None
    base = instructor.email.split("@")[0] if instructor.email else instructor.external_id
    base = re.sub(r"[^\w.@+-]+", ".", base.removeprefix("name:")).strip(".").lower() or "instructor"
    password = password or secrets.token_urlsafe(9)
    parts = instructor.name.split()
    user = get_user_model().objects.create_user(
        username=_unique_username(base),
        password=password,
        email=instructor.email,
        first_name=parts[0] if parts else "",
        last_name=" ".join(parts[1:]),
    )
    instructor.user = user
    instructor.save(update_fields=["user"])
    return user.username, password
