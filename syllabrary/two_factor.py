"""Two-factor sign-in (a code from an authenticator app) for username-and-password sign-ins.

Who must use it is set by TWO_FACTOR_REQUIRED:

* ``admins`` (the default): anyone who can open the admin (staff and
  superusers), when they sign in with a username and password;
* ``everyone``: every username-and-password sign-in;
* ``off``: nobody has to, though anyone may turn it on for their own account.

Single sign-on and LMS launches are not asked for a code: the identity
provider or the LMS already checked the person (require MFA there).

The codes are standard time-based one-time passwords (RFC 6238: six digits,
every 30 seconds, SHA-1), which every authenticator app supports (Microsoft
Authenticator, Google Authenticator, Duo Mobile, 1Password and others). Each
person also gets ten single-use recovery codes, stored only as hashes.
``manage.py reset_two_factor USERNAME`` clears someone's setup when they lose
their phone.

How it fits into sign-in: a successful password sign-in on the sign-in page or
the admin sign-in page marks the session "code still needed"
(``SESSION_KEY``); until the code is given, TwoFactorMiddleware lets that
session reach only the code pages and sign-out.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib.auth import user_logged_in
from django.contrib.auth.hashers import check_password, make_password
from django.dispatch import receiver
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

SESSION_KEY = "two_factor_pending"
NEW_SECRET_KEY = "two_factor_new_secret"
RESETTING_KEY = "two_factor_resetting"
FAILURES_KEY = "two_factor_failures"
MAX_FAILURES = 5
STEP = 30
DIGITS = 6
RECOVERY_CODES = 10
# Paths a "code still needed" session may open (besides the code pages themselves).
_ALLOWED_PAGES: set[str] | None = None


def _allowed(path: str) -> bool:
    """Pages a signed-in session may reach before giving its code: the code pages
    themselves, sign-out, and static files. The manage page is NOT allowed: until
    the code is given, it would tell a password thief when two-factor was set up
    and how many recovery codes are left."""
    global _ALLOWED_PAGES
    if _ALLOWED_PAGES is None:
        _ALLOWED_PAGES = {
            reverse("two_factor_verify"),
            reverse("two_factor_setup"),
            reverse("logout"),
            reverse("admin:logout"),
        }
    return path in _ALLOWED_PAGES or path.startswith(settings.STATIC_URL)


# --- The codes ---------------------------------------------------------------------


def new_secret() -> str:
    """A random 160-bit key, in the base32 form authenticator apps take."""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    secret = secret.strip().replace(" ", "").upper()
    return base64.b32decode(secret + "=" * (-len(secret) % 8))


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(_key(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP)


def matching_step(secret: str, code: str, after: int = -1, now: float | None = None) -> int | None:
    """The time step the code belongs to (allowing one step of clock drift either way),
    or None. A step at or before ``after`` (the last one used) is refused, so a code
    can't be used twice."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    step = current_step(now)
    for s in (step, step - 1, step + 1):
        if s > after and hmac.compare_digest(code_at(secret, s), code):
            return s
    return None


def setup_uri(secret: str, username: str, issuer: str) -> str:
    """The otpauth:// address an authenticator app reads from the QR code."""
    label = quote(f"{issuer}:{username}")
    query = urlencode({"secret": secret, "issuer": issuer, "digits": DIGITS, "period": STEP}, quote_via=quote)
    return f"otpauth://totp/{label}?{query}"


def qr_svg(uri: str) -> str:
    """The QR code as inline SVG (no image request, so the page's security policy is unchanged)."""
    import segno

    return segno.make(uri, error="m").svg_inline(scale=5, border=4, dark="#000", light="#fff", title="QR code")


def grouped(secret: str) -> str:
    """The key in groups of four, easier to type into an app by hand."""
    return " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))


def new_recovery_codes() -> list[str]:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i
    return [
        "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2)) for _ in range(RECOVERY_CODES)
    ]


def hash_codes(codes: list[str]) -> list[str]:
    return [make_password(c) for c in codes]


def use_recovery_code(device, code: str) -> bool:
    """True, and the code crossed off, if it is one of the device's unused recovery codes."""
    code = (code or "").strip().lower().replace(" ", "")
    if code.isdigit():
        return False  # an app code; don't spend ten password-hash checks on it
    if len(code) == 8 and "-" not in code:
        code = code[:4] + "-" + code[4:]
    remaining = list(device.recovery_codes or [])
    for i, hashed in enumerate(remaining):
        if check_password(code, hashed):
            del remaining[i]
            device.recovery_codes = remaining
            device.last_used = timezone.now()
            device.save(update_fields=["recovery_codes", "last_used"])
            return True
    return False


def code_locked_seconds(user) -> int:
    """Seconds until this person may try codes again (0: now). Wrong codes share the
    sign-in throttle's model and escalating pauses, under a key of their own, so a
    fresh sign-in (which clears the password counter) gives no fresh guesses and
    ``manage.py unlock_login`` frees both."""
    from . import login_throttle

    return login_throttle.code_locked_seconds(user.get_username())


def record_code_failure(user) -> bool:
    """Count one wrong code; every MAX_FAILURES in a row start a pause. True if this one did."""
    from . import login_throttle

    return login_throttle.record_code_failure(user.get_username(), MAX_FAILURES)


def clear_code_failures(user) -> None:
    from . import login_throttle

    login_throttle.clear_code(user.get_username())


# --- Who needs it -------------------------------------------------------------------


def policy() -> str:
    return getattr(settings, "TWO_FACTOR_REQUIRED", "admins")


def policy_requires(user) -> bool:
    """Does TWO_FACTOR_REQUIRED cover this person? (One copy of the rule: the manage
    page uses it to refuse turning two-factor off.)"""
    mode = policy()
    if mode == "everyone":
        return True
    if mode == "admins":
        return bool(user.is_staff or user.is_superuser)
    return False


def required_for(user) -> bool:
    """Must this person give a code after signing in with a password?"""
    if not getattr(user, "is_authenticated", False):
        return False
    # Anyone who turned it on is always asked, covered by the policy or not.
    return device_for(user) is not None or policy_requires(user)


def device_for(user):
    """The person's device, or None. A device only exists confirmed: the new secret
    waits in the session until the first code proves the app has it."""
    from .models import TwoFactorDevice

    return TwoFactorDevice.objects.filter(user=user).first()


def _password_sign_in(request) -> bool:
    """True when a password form checked this request (ThrottleMixin sets the mark).

    Tied to the password check itself, not to a URL name, so a password page added
    or renamed later cannot skip two-factor: every password form goes through the
    sign-in throttle, and single sign-on and LTI launches never set the mark."""
    return bool(getattr(request, "_password_verified", False))


@receiver(user_logged_in)
def _ask_for_code(sender, request, user, **kwargs):
    if request is None or not hasattr(request, "session"):
        return
    request.session.pop(FAILURES_KEY, None)
    if _password_sign_in(request) and required_for(user):
        request.session[SESSION_KEY] = True
    else:
        request.session.pop(SESSION_KEY, None)


def pending(request) -> bool:
    return bool(getattr(request, "session", None) and request.session.get(SESSION_KEY))


def safe_next(request, value: str | None) -> str:
    if value and url_has_allowed_host_and_scheme(value, {request.get_host()}, require_https=request.is_secure()):
        return value
    user = request.user
    return reverse("admin:index") if (user.is_staff or user.is_superuser) else settings.LOGIN_REDIRECT_URL


class TwoFactorMiddleware:
    """Until the code is given, a signed-in session can reach only the code pages and sign-out."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if pending(request) and request.user.is_authenticated:
            path = request.path_info
            if not _allowed(path):
                target = "two_factor_verify" if device_for(request.user) else "two_factor_setup"
                url = reverse(target)
                if request.method == "GET":
                    url += "?" + urlencode({"next": request.get_full_path()})
                return redirect(url)
        return self.get_response(request)
