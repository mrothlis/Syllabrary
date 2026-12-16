"""Slow down password guessing on the sign-in pages.

Two counters, kept in the database (the LoginThrottle model) so that every
web worker, every restart and every kind of install (Docker, a Linux
service, Windows and IIS, cloud platforms) shares them:

* Per username: after LOGIN_MAX_FAILURES failed sign-ins, sign-in for that
  username pauses.
* Per network address: after LOGIN_MAX_FAILURES_PER_IP failed sign-ins from
  one address, for any usernames, sign-in from that address pauses. Behind a
  shared network address (NAT) many people share one address, so this limit is higher.

Pauses are short at first and grow: 1 minute, then 2, 4, 8 ... up to
LOGIN_LOCKOUT_MINUTES. So someone else guessing at an account (including the
break-glass superuser) can only keep it paused for a few minutes at a time,
and every guess they make from one address brings that address closer to its
own pause. After a day with no failures the counters start again. A
successful sign-in clears the username's counter (not the address's).
``manage.py unlock_login USERNAME`` ends a pause at once.

Used by the faculty sign-in page and the admin sign-in page; SSO,
once set up, does its own throttling.
"""

from __future__ import annotations

import hashlib
import math
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.db import IntegrityError, transaction
from django.utils import timezone

LOCKED_MESSAGE = "Too many failed sign-in attempts. Wait {minutes} and try again."
FIRST_PAUSE_SECONDS = 60
FORGET_AFTER = timedelta(days=1)


def _hash(kind: str, value: str) -> str:
    return f"{kind}:" + hashlib.sha256((value or "").strip().lower().encode()).hexdigest()[:40]


def username_key(username: str) -> str:
    return _hash("user", username)


def code_key(username: str) -> str:
    """The wrong two-factor-code counter for one username (used by two_factor.py)."""
    return _hash("2fa", username)


def ip_key(ip: str) -> str:
    return _hash("ip", ip)


def _keys(username: str, ip: str) -> list[tuple[str, int]]:
    keys = [(username_key(username), settings.LOGIN_MAX_FAILURES)]
    if ip:
        keys.append((ip_key(ip), getattr(settings, "LOGIN_MAX_FAILURES_PER_IP", 0)))
    return [(k, limit) for k, limit in keys if limit > 0]


def pause_seconds(lockouts: int) -> int:
    """How long the n-th pause lasts: 1, 2, 4, 8 ... minutes, at most LOGIN_LOCKOUT_MINUTES."""
    longest = max(settings.LOGIN_LOCKOUT_MINUTES, 1) * 60
    return min(FIRST_PAUSE_SECONDS * 2 ** max(lockouts - 1, 0), longest)


def _seconds_until_open(keys: list[str]) -> int:
    from .models import LoginThrottle

    if not keys:
        return 0
    now = timezone.now()
    until = LoginThrottle.objects.filter(key__in=keys, locked_until__gt=now).values_list("locked_until", flat=True)
    return max((math.ceil((u - now).total_seconds()) for u in until), default=0)


def locked_seconds(username: str, ip: str = "") -> int:
    """Seconds until sign-in is allowed again for this username and address (0: allowed now)."""
    return _seconds_until_open([k for k, _ in _keys(username, ip)])


def is_locked(username: str, ip: str = "") -> bool:
    return locked_seconds(username, ip) > 0


def _record(key: str, limit: int, now) -> bool:
    """Count one failure on this key. True if this failure started a pause."""
    from .models import LoginThrottle

    for _attempt in range(2):  # a second try if another worker created the row at the same moment
        try:
            with transaction.atomic():
                row, _ = LoginThrottle.objects.select_for_update().get_or_create(key=key)
                if row.updated and row.updated < now - FORGET_AFTER:
                    row.failures, row.lockouts = 0, 0
                if row.locked_until and row.locked_until > now:
                    return False  # already paused; tries during a pause don't count
                row.failures += 1
                locked = row.failures >= limit
                if locked:
                    row.lockouts += 1
                    row.failures = 0
                    row.locked_until = now + timedelta(seconds=pause_seconds(row.lockouts))
                row.save()
                return locked
        except IntegrityError:
            continue
    return False


def record_failure(username: str, ip: str = "") -> None:
    now = timezone.now()
    for key, limit in _keys(username, ip):
        _record(key, limit, now)
    from .models import LoginThrottle

    LoginThrottle.objects.filter(updated__lt=now - FORGET_AFTER).delete()


# --- The two-factor wrong-code counter (two_factor.py uses these) -------------------
# Same model and same escalating pauses, but its own key, so that signing in again
# (which clears the password counter) gives no fresh code guesses.


def code_locked_seconds(username: str) -> int:
    return _seconds_until_open([code_key(username)])


def record_code_failure(username: str, limit: int) -> bool:
    """Count one wrong code. True if this one started a pause."""
    return _record(code_key(username), limit, timezone.now())


def clear_code(username: str) -> None:
    from .models import LoginThrottle

    LoginThrottle.objects.filter(key=code_key(username)).delete()


def clear(username: str) -> None:
    from .models import LoginThrottle

    LoginThrottle.objects.filter(key=username_key(username)).delete()


def _wait_text(seconds: int) -> str:
    minutes = max(1, math.ceil(seconds / 60))
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


class ThrottleMixin:
    def clean(self):
        from . import audit

        username = self.data.get("username", "")
        request = getattr(self, "request", None)
        ip = audit.client_ip(request)
        wait = locked_seconds(username, ip)
        if wait:
            self.locked = True
            audit.record("auth.locked_out", request, username=username[:150])
            raise forms.ValidationError(LOCKED_MESSAGE.format(minutes=_wait_text(wait)), code="locked")
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            record_failure(username, ip)
            raise
        clear(username)
        if request is not None:
            # two_factor._password_sign_in reads this: "a password was checked here".
            request._password_verified = True
        return cleaned

    def confirm_login_allowed(self, user):
        # With single sign-on turned on and LOCAL_LOGIN=admins-only, passwords work
        # only for superusers: the break-glass account if single sign-on is down.
        if settings.LOCAL_LOGIN == "admins-only" and not user.is_superuser:
            # Same answer as a wrong password, so the page doesn't reveal
            # whether a password was right. The page itself says to use SSO.
            raise forms.ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
                params={"username": self.username_field.verbose_name},
            )
        super().confirm_login_allowed(user)


class ThrottledAuthenticationForm(ThrottleMixin, AuthenticationForm):
    locked = False


class ThrottledAdminAuthenticationForm(ThrottleMixin, AdminAuthenticationForm):
    locked = False
