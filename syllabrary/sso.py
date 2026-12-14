"""Who someone is after single sign-on, and which account they get.

django-allauth handles the SAML / OpenID Connect exchange. This module decides
what happens next, before allauth's own sign-up flow can run:

1. Read email, name, employee ID and groups from what the institutional service sent,
   using the attribute names in settings.SSO_ATTRIBUTES.
2. Refuse people outside SSO_ALLOWED_EMAIL_DOMAINS or SSO_ALLOWED_GROUPS.
3. Find their account: one already linked to this institutional identity (moving a
   link made by email under older versions to the stable ID); else the
   login of the instructor matched to their row in the instructor directory
   (found by the sign-in ID, employee ID or email; see syllabrary/directory.py);
   else the login of the instructor record with the same email; else the instructor
   record whose SIS ID equals their employee ID; else an existing account with
   the same email. An instructor record without a login gets one.
   Administrator (staff) and superuser accounts are never linked this way
   unless SSO_LINK_STAFF_BY_EMAIL / SSO_LINK_SUPERUSERS say so; an
   administrator links them by hand instead. With OpenID Connect, an email
   the sign-in service marks as unverified is refused.
4. Otherwise create an account if SSO_AUTO_CREATE_USERS is on, or refuse.
5. If SSO_ADMIN_GROUPS is set, make the account an administrator or not to
   match their groups, at every sign-in. Superusers are never changed.

Every refusal shows a page saying why and what to ask IT staff for.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.base import AuthError
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import transaction
from django.shortcuts import redirect, render

from . import audit, directory
from . import connection_settings as conf
from .accounts import _unique_username
from .models import Instructor

log = logging.getLogger(__name__)

ADMIN_GROUP_NAME = "Syllabrary administrators (from single sign-on)"
ADMIN_APPS = ["syllabrary", "integrations"]


@dataclass
class Identity:
    email: str = ""
    first_name: str = ""
    last_name: str = ""
    employee_id: str = ""
    groups: list[str] = field(default_factory=list)
    # The value the instructor directory's sign-in ID column holds (INSTRUCTOR_DIRECTORY_SSO_VALUE).
    directory_value: str = ""

    def group_set(self) -> set[str]:
        return {g.strip().lower() for g in self.groups if g and g.strip()}


def _raw_attributes(sociallogin) -> dict:
    """What the institutional service sent, as {name: [values]} for both protocols."""
    data = sociallogin.account.extra_data or {}
    if isinstance(data.get("id_token"), dict) or isinstance(data.get("userinfo"), dict):
        # OpenID Connect: claims from the ID token, then the userinfo endpoint.
        merged = {}
        for part in (data.get("id_token"), data.get("userinfo")):
            if isinstance(part, dict):
                merged.update(part)
        data = merged
    out = {}
    for key, value in data.items():
        if value is None or value == "":
            continue
        out[key] = value if isinstance(value, list) else [value]
    return out


def _first(raw: dict, names: list[str]) -> str:
    for name in names:
        for value in raw.get(name) or []:
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return str(value)
    return ""


def _all(raw: dict, names: list[str]) -> list[str]:
    values: list[str] = []
    for name in names:
        for value in raw.get(name) or []:
            if isinstance(value, str) and value.strip():
                values.append(value.strip())
    return values


def identity_from(sociallogin) -> Identity:
    names = conf.sso_attributes()
    raw = _raw_attributes(sociallogin)
    user = sociallogin.user
    email = _first(raw, names["email"]) or (getattr(user, "email", "") or "")
    first = _first(raw, names["first_name"]) or (getattr(user, "first_name", "") or "")
    last = _first(raw, names["last_name"]) or (getattr(user, "last_name", "") or "")
    if not (first or last):
        full = _first(raw, names["full_name"])
        first, _, last = full.partition(" ")
    identity = Identity(
        email=email.lower() if "@" in email else "",
        first_name=first[:150],
        last_name=last[:150],
        employee_id=_first(raw, names["employee_id"]),
        groups=_all(raw, names["groups"]),
    )
    identity.directory_value = directory_value(sociallogin, raw, identity)
    return identity


def directory_value(sociallogin, raw: dict, identity: Identity) -> str:
    """What to look for in the instructor directory's sign-in ID column."""
    which = (conf.value("INSTRUCTOR_DIRECTORY_SSO_VALUE") or "uid").strip()
    if which.lower() == "uid":
        return str(getattr(sociallogin.account, "uid", "") or "")
    if which.lower() == "email":
        return identity.email
    if which.lower() == "employee_id":
        return identity.employee_id
    return _first(raw, [which])


def refuse(request, title: str, message: str, ask_it: str = "") -> ImmediateHttpResponse:
    log.warning("Single sign-on refused: %s", title)
    response = render(
        request,
        "registration/sso_refused.html",
        {
            "title": title,
            "message": message,
            "ask_it": ask_it,
            "local_login": settings.LOCAL_LOGIN == "everyone",
        },
        status=403,
    )
    exc = ImmediateHttpResponse(response)
    exc.audit_reason = title
    return exc


def domain_allowed(email: str) -> bool:
    allowed = conf.value("SSO_ALLOWED_EMAIL_DOMAINS")
    if not allowed:
        return True
    domain = email.rpartition("@")[2]
    return any(domain == d or domain.endswith("." + d) for d in allowed)


def groups_allowed(identity: Identity) -> bool:
    allowed = {g.lower() for g in conf.value("SSO_ALLOWED_GROUPS")}
    return not allowed or bool(allowed & identity.group_set())


def is_admin(identity: Identity) -> bool:
    admin = {g.lower() for g in conf.value("SSO_ADMIN_GROUPS")}
    return bool(admin & identity.group_set())


def admin_group() -> Group:
    """A Django group with every permission on Syllabrary's own data."""
    group, created = Group.objects.get_or_create(name=ADMIN_GROUP_NAME)
    perms = Permission.objects.filter(content_type__app_label__in=ADMIN_APPS)
    if created or group.permissions.count() != perms.count():
        group.permissions.set(perms)
    return group


def apply_roles(user, identity: Identity) -> None:
    """Administrator or not, following SSO_ADMIN_GROUPS. Leaves superusers alone."""
    if not conf.value("SSO_ADMIN_GROUPS") or user.is_superuser:
        return
    group = admin_group()
    make_admin = is_admin(identity)
    if make_admin != user.is_staff:
        user.is_staff = make_admin
        user.save(update_fields=["is_staff"])
        log.info("Single sign-on: %s %s administrator", user.username, "made" if make_admin else "no longer")
        audit.record("auth.sso_admin_role", user=user, administrator=make_admin)
    if make_admin:
        user.groups.add(group)
    else:
        user.groups.remove(group)


def _instructor_for(identity: Identity) -> Instructor | None:
    found = directory.instructor_for_sign_in(identity.directory_value, identity.employee_id, identity.email)
    if found:
        return found
    if identity.email:
        found = Instructor.objects.filter(email__iexact=identity.email).order_by("user_id").first()
        if found:
            return found
    if identity.employee_id:
        return Instructor.objects.filter(external_id=identity.employee_id).first()
    return None


def _link_instructor(user, identity: Identity) -> None:
    """Give an instructor record with no login this account."""
    if Instructor.objects.filter(user=user).exists():
        return
    inst = _instructor_for(identity)
    if inst and inst.user_id is None:
        inst.user = user
        inst.save(update_fields=["user"])


def _new_user(identity: Identity, instructor: Instructor | None):
    first, last = identity.first_name, identity.last_name
    if instructor and not (first or last):
        parts = instructor.name.split()
        first, last = (parts[0] if parts else ""), " ".join(parts[1:])
    base = identity.email.split("@")[0] if identity.email else (identity.employee_id or "user")
    user = get_user_model()(
        username=_unique_username(base),
        email=identity.email,
        first_name=first,
        last_name=last,
    )
    user.set_unusable_password()
    user.save()
    audit.record("auth.sso_account_created", user=user)
    return user


def email_verified(sociallogin) -> bool | None:
    """The OpenID Connect email_verified claim: True, False, or None when not sent."""
    values = _raw_attributes(sociallogin).get("email_verified") or []
    if not values:
        return None
    value = values[0]
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def adopt_email_link(sociallogin, identity: Identity) -> None:
    """Move a sign-in linked by email (older versions' default) to the stable ID now sent.

    Before email was dropped from the default ID attributes, a SAML service
    that sent none of the stable IDs had its people linked by email address.
    Their next sign-in arrives with the NameID instead; this finds the old link
    and updates it, so the person keeps their account.
    """
    if sociallogin.is_existing or not identity.email:
        return
    account = sociallogin.account
    legacy = list(
        SocialAccount.objects.filter(provider=account.provider, uid__iexact=identity.email).exclude(uid=account.uid)[:2]
    )
    if len(legacy) != 1:
        return
    old = legacy[0]
    log.info("Single sign-on: link for %s moved from its email address to the stable ID", old.user)
    audit.record("auth.sso_link_updated", user=old.user, provider=account.provider)
    old.uid = account.uid
    old.save(update_fields=["uid"])
    sociallogin.lookup()


def _refuse_admin_link(request, sociallogin, user, setting: str) -> ImmediateHttpResponse:
    account = sociallogin.account if sociallogin is not None else None
    log.warning(
        "Single sign-on did not connect to administrator account %r automatically. To connect it by hand: "
        "Admin, Social accounts, Add: user %r, provider %r, UID %r. Or set %s=true for one sign-in.",
        user.username,
        user.username,
        getattr(account, "provider", ""),
        getattr(account, "uid", ""),
        setting,
    )
    return refuse(
        request,
        "This is an administrator account",
        "Your email address belongs to a Syllabrary administrator account. To keep administrator "
        "accounts safe, single sign-on does not connect to them on its own.",
        "Ask another Syllabrary administrator to connect your single sign-on to this account by hand. "
        'The server log line "did not connect to administrator account" has the values they need, and '
        'docs/single-sign-on.md ("Administrator accounts and single sign-on") has the steps. Until then, '
        "sign in with your username and password.",
    )


def find_or_create_user(request, identity: Identity, sociallogin=None):
    User = get_user_model()
    instructor = _instructor_for(identity)
    if instructor and instructor.user_id:
        user = instructor.user
    else:
        user = User.objects.filter(email__iexact=identity.email).order_by("id").first() if identity.email else None
    if user is not None:
        if user.is_superuser and not settings.SSO_LINK_SUPERUSERS:
            raise _refuse_admin_link(request, sociallogin, user, "SSO_LINK_SUPERUSERS")
        if user.is_staff and not user.is_superuser and not settings.SSO_LINK_STAFF_BY_EMAIL:
            raise _refuse_admin_link(request, sociallogin, user, "SSO_LINK_STAFF_BY_EMAIL")
        if not user.is_active:
            raise refuse(
                request,
                "This account is turned off",
                "Your Syllabrary account has been deactivated.",
                "Ask the Syllabrary administrator to reactivate it.",
            )
        return user
    if instructor is None and not conf.value("SSO_AUTO_CREATE_USERS"):
        raise refuse(
            request,
            "No Syllabrary account for you yet",
            "Single sign-on worked, but you are not listed as an instructor in the class "
            "schedule and new accounts are not created automatically.",
            "If you teach a course this term, ask the Syllabrary administrator to add you.",
        )
    return _new_user(identity, instructor)


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        # The refusal is recorded after the transaction is undone, so it is kept.
        try:
            with transaction.atomic():
                self._pre_social_login(request, sociallogin)
        except ImmediateHttpResponse as exc:
            if getattr(exc, "audit_reason", ""):
                identity = identity_from(sociallogin)
                audit.record("auth.sso_refused", request, reason=exc.audit_reason, email=identity.email or "-")
            raise

    def _pre_social_login(self, request, sociallogin):
        identity = identity_from(sociallogin)
        if not identity.email:
            raise refuse(
                request,
                "Single sign-on did not send your email address",
                "Syllabrary needs your email address to find your courses.",
                "Ask IT staff to release the email (mail) attribute to Syllabrary.",
            )
        if settings.SSO_PROTOCOL == "oidc":
            verified = email_verified(sociallogin)
            if verified is False or (verified is None and settings.SSO_OIDC_REQUIRE_EMAIL_VERIFIED):
                raise refuse(
                    request,
                    "Your email address isn't verified",
                    "The single sign-on service says it has not checked that this email address belongs "
                    "to you, so Syllabrary can't use it to find your account.",
                    "Ask IT staff to verify the email address on your account, or to send the "
                    "email_verified claim to Syllabrary.",
                )
        if not domain_allowed(identity.email):
            raise refuse(
                request,
                "This email address can't sign in here",
                f"Only accounts at {', '.join(conf.value('SSO_ALLOWED_EMAIL_DOMAINS'))} can use this site.",
            )
        if not groups_allowed(identity):
            raise refuse(
                request,
                "Your account isn't allowed to sign in here",
                "Single sign-on worked, but your account is not in a group allowed to use Syllabrary.",
                "If you teach or support courses, ask the Syllabrary administrator.",
            )
        adopt_email_link(sociallogin, identity)
        if sociallogin.is_existing:
            user = sociallogin.user
            if not user.is_active:
                raise refuse(
                    request,
                    "This account is turned off",
                    "Your Syllabrary account has been deactivated.",
                    "Ask the Syllabrary administrator to reactivate it.",
                )
        else:
            user = find_or_create_user(request, identity, sociallogin)
            sociallogin.connect(request, user)
        _link_instructor(user, identity)
        apply_roles(user, identity)

    def is_open_for_signup(self, request, sociallogin):
        # Accounts are created in pre_social_login; allauth's sign-up form never runs.
        return False

    def on_authentication_error(self, request, provider, error=None, exception=None, extra_context=None):
        if error == AuthError.CANCELLED:
            messages.info(request, "Single sign-on was canceled.")
            raise ImmediateHttpResponse(redirect("login"))
        reason = (extra_context or {}).get("saml_last_error_reason", "")
        log.warning("Single sign-on failed: %s %s %s", error, exception or "", reason)
        audit.record("auth.sso_failed", request, error=error or "", reason=reason or "")
        raise refuse(
            request,
            "Single sign-on didn't finish",
            "The single sign-on service did not complete the sign-in. Try again; if it keeps "
            "happening, the connection between Syllabrary and single sign-on needs attention.",
            'Ask the Syllabrary administrator to check the server log for "Single sign-on failed".',
        )


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return False
