"""Single sign-on (SSO) settings, read from environment variables.

Syllabrary signs people in through django-allauth, which speaks both
protocols institutions use:

* SAML 2.0: Shibboleth / InCommon, Microsoft ADFS, Microsoft Entra ID,
  Okta, Google Workspace, and most others.
* OpenID Connect (OIDC): Microsoft Entra ID, Okta, Google, Keycloak, and others.

One institution normally has one sign-in service, so Syllabrary is set up for one
at a time with SSO_PROTOCOL=saml or SSO_PROTOCOL=oidc. Every value comes from
the environment; nothing institution-specific lives in the code. See
docs/single-sign-on.md for what each setting means and what to ask IT staff.

This module only builds settings. It must not import Django models.
"""

from __future__ import annotations

import datetime
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

# The name under which Syllabrary's one SSO connection is registered. It is
# part of the URLs IT staff need (redirect URI, ACS URL, metadata URL), so
# it is fixed: changing it would break a connection that already works.
SSO_SLUG = "campus"

# Attribute (SAML) or claim (OIDC) names to look for, in order. Each setting
# can be overridden with a comma-separated list, e.g.
# SSO_ATTR_EMAIL=mail,urn:oid:0.9.2342.19200300.100.1.3
# The defaults cover Shibboleth/InCommon (urn:oid names and friendly names),
# Microsoft Entra ID and ADFS (schemas.xmlsoap.org claim URIs), Okta and
# Google (plain names) and standard OIDC claims.
DEFAULT_ATTRIBUTES = {
    # Stable, never-reused ID for the person. Used only to recognize a returning
    # person; if none is sent, the SAML NameID is used (OIDC always uses "sub").
    # Email addresses are deliberately not on this list: they can change and be
    # given to someone else later. Sign-ins linked by email under older
    # versions are moved to the new ID on the person's next sign-in.
    "uid": [
        "sub",
        "urn:oasis:names:tc:SAML:attribute:subject-id",
        "urn:oid:1.3.6.1.4.1.5923.1.1.1.6",  # eduPersonPrincipalName
        "eduPersonPrincipalName",
        "http://schemas.microsoft.com/identity/claims/objectidentifier",
        "oid",
    ],
    "email": [
        "email",
        "mail",
        "urn:oid:0.9.2342.19200300.100.1.3",
        "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
        "emailAddress",
        "upn",
        "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/upn",
        "preferred_username",
    ],
    "first_name": [
        "given_name",
        "givenName",
        "firstName",
        "urn:oid:2.5.4.42",
        "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/givenname",
    ],
    "last_name": [
        "family_name",
        "sn",
        "surname",
        "lastName",
        "urn:oid:2.5.4.4",
        "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/surname",
    ],
    "full_name": [
        "name",
        "displayName",
        "urn:oid:2.16.840.1.113730.3.1.241",
        "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name",
    ],
    # The ID your student information system uses for instructors (for example
    # the Banner ID). Institutions release it under many names, so set
    # SSO_ATTR_EMPLOYEE_ID to the name IT staff give you.
    "employee_id": [
        "employee_id",
        "employeeID",
        "employeeNumber",
        "urn:oid:2.16.840.1.113730.3.1.3",
        "http://schemas.microsoft.com/ws/2008/06/identity/claims/employeeid",
    ],
    # Groups, roles or affiliations. All values of every name found are used.
    "groups": [
        "groups",
        "roles",
        "memberOf",
        "eduPersonAffiliation",
        "urn:oid:1.3.6.1.4.1.5923.1.1.1.1",
        "eduPersonScopedAffiliation",
        "urn:oid:1.3.6.1.4.1.5923.1.1.1.9",
        "eduPersonEntitlement",
        "urn:oid:1.3.6.1.4.1.5923.1.1.1.7",
        "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups",
        "http://schemas.microsoft.com/ws/2008/06/identity/claims/role",
    ],
}

PROTOCOLS = {"", "saml", "oidc"}


def _list(env, name: str) -> list[str]:
    return [v.strip() for v in env.get(name, "").split(",") if v.strip()]


def _bool(env, name: str, default: bool = False) -> bool:
    return env.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _date(env, name: str) -> datetime.date | None:
    """The value of ``name`` as a date, or None when unset."""
    raw = env.get(name, "").strip()
    if not raw:
        return None
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be a date written as YYYY-MM-DD, not {raw!r}.") from None


def _pem_body(text: str) -> str:
    """A certificate or key as python3-saml wants it: the PEM text, or just its base64."""
    return text.strip()


def _value_or_file(env, name: str) -> str:
    """NAME holds the value itself; NAME_FILE holds a path to a file with it."""
    path = env.get(f"{name}_FILE", "").strip()
    if path:
        try:
            return _pem_body(Path(path).read_text())
        except OSError as exc:
            raise RuntimeError(f"{name}_FILE is set to {path!r}, but that file can't be read: {exc}") from exc
    return _pem_body(env.get(name, ""))


def attribute_names(env=os.environ) -> dict[str, list[str]]:
    """Attribute/claim names to look for, defaults overridden by SSO_ATTR_* settings."""
    names = {}
    for key, default in DEFAULT_ATTRIBUTES.items():
        names[key] = _list(env, f"SSO_ATTR_{key.upper()}") or list(default)
    return names


def build(env=os.environ) -> dict:
    """All SSO-related Django settings, as a dict to merge into settings.py."""
    protocol = env.get("SSO_PROTOCOL", "").strip().lower()
    if protocol not in PROTOCOLS:
        raise RuntimeError("SSO_PROTOCOL must be empty (no single sign-on), saml or oidc.")

    local_login = env.get("LOCAL_LOGIN", "everyone").strip().lower()
    if local_login not in {"everyone", "admins-only"}:
        raise RuntimeError("LOCAL_LOGIN must be everyone or admins-only.")

    out = {
        "SSO_PROTOCOL": protocol,
        "SSO_ENABLED": bool(protocol),
        "SSO_SLUG": SSO_SLUG,
        "SSO_BUTTON_LABEL": env.get("SSO_BUTTON_LABEL", "").strip() or "Sign in with your institutional account",
        "SSO_ATTRIBUTES": attribute_names(env),
        # Only these email domains may sign in (strongly recommended), e.g. "example.edu".
        # Subdomains count: "example.edu" also allows "mail.example.edu".
        "SSO_ALLOWED_EMAIL_DOMAINS": [d.lower().lstrip("@") for d in _list(env, "SSO_ALLOWED_EMAIL_DOMAINS")],
        # If set, only people with at least one of these group/affiliation values may sign in.
        "SSO_ALLOWED_GROUPS": _list(env, "SSO_ALLOWED_GROUPS"),
        # People with one of these values become Syllabrary administrators.
        "SSO_ADMIN_GROUPS": _list(env, "SSO_ADMIN_GROUPS"),
        # Create an account for someone who signs in but matches no instructor
        # record or existing account (chairs, staff, new hires not yet in the SIS).
        "SSO_AUTO_CREATE_USERS": _bool(env, "SSO_AUTO_CREATE_USERS", True),
        # Let SSO sign in to an existing superuser account with the same email.
        # Off by default so the break-glass admin account stays password-only.
        "SSO_LINK_SUPERUSERS": _bool(env, "SSO_LINK_SUPERUSERS", False),
        # Let a first sign-in through single sign-on connect to an existing administrator (staff)
        # account with the same email. Off by default: an administrator links
        # those by hand (docs/single-sign-on.md). Superusers also need SSO_LINK_SUPERUSERS.
        "SSO_LINK_STAFF_BY_EMAIL": _bool(env, "SSO_LINK_STAFF_BY_EMAIL", False),
        # OpenID Connect: refuse sign-ins whose email_verified claim is missing.
        # (A claim that is present and false is always refused.)
        "SSO_OIDC_REQUIRE_EMAIL_VERIFIED": _bool(env, "SSO_OIDC_REQUIRE_EMAIL_VERIFIED", False),
        # With SSO on, SSO_ALLOWED_EMAIL_DOMAINS must be set unless this is true.
        "SSO_ALLOW_ANY_DOMAIN": _bool(env, "SSO_ALLOW_ANY_DOMAIN", False),
        # When the client secret (OIDC) or signing certificate (SAML) expires,
        # as YYYY-MM-DD. The Site check page and health alerts then warn 30 days
        # ahead, instead of sign-in breaking by surprise. Entra ID client
        # secrets expire after at most two years.
        "SSO_SECRET_EXPIRES": _date(env, "SSO_SECRET_EXPIRES"),
        "LOCAL_LOGIN": local_login,
    }
    if local_login == "admins-only" and not protocol:
        raise RuntimeError(
            "LOCAL_LOGIN=admins-only needs single sign-on set up (SSO_PROTOCOL), or nobody but admins could sign in."
        )

    providers: dict = {}
    if protocol == "oidc":
        issuer = env.get("SSO_OIDC_ISSUER", "").strip()
        client_id = env.get("SSO_OIDC_CLIENT_ID", "").strip()
        secret = _value_or_file(env, "SSO_OIDC_CLIENT_SECRET")
        missing = [
            n
            for n, v in [
                ("SSO_OIDC_ISSUER", issuer),
                ("SSO_OIDC_CLIENT_ID", client_id),
                ("SSO_OIDC_CLIENT_SECRET", secret),
            ]
            if not v
        ]
        if missing:
            raise RuntimeError(f"SSO_PROTOCOL=oidc also needs: {', '.join(missing)}.")
        scopes = _list(env, "SSO_OIDC_SCOPES") or ["openid", "email", "profile"]
        app_settings = {"server_url": issuer.rstrip("/")}
        if env.get("SSO_OIDC_TOKEN_AUTH_METHOD", "").strip():
            app_settings["token_auth_method"] = env["SSO_OIDC_TOKEN_AUTH_METHOD"].strip()
        providers["openid_connect"] = {
            "OAUTH_PKCE_ENABLED": True,
            "SCOPE": scopes,
            "APPS": [
                {
                    "provider_id": SSO_SLUG,
                    "name": out["SSO_BUTTON_LABEL"],
                    "client_id": client_id,
                    "secret": secret,
                    "settings": app_settings,
                }
            ],
        }
    elif protocol == "saml":
        metadata_url = env.get("SSO_SAML_IDP_METADATA_URL", "").strip()
        entity_id = env.get("SSO_SAML_IDP_ENTITY_ID", "").strip()
        sso_url = env.get("SSO_SAML_IDP_SSO_URL", "").strip()
        idp_cert = _value_or_file(env, "SSO_SAML_IDP_CERT")
        if not entity_id:
            raise RuntimeError(
                "SSO_PROTOCOL=saml needs SSO_SAML_IDP_ENTITY_ID (the single sign-on service's entity ID)."
            )
        idp = {"entity_id": entity_id}
        if metadata_url:
            idp["metadata_url"] = metadata_url
        elif sso_url and idp_cert:
            idp.update({"sso_url": sso_url, "x509cert": idp_cert})
            if env.get("SSO_SAML_IDP_SLO_URL", "").strip():
                idp["slo_url"] = env["SSO_SAML_IDP_SLO_URL"].strip()
        else:
            raise RuntimeError(
                "SSO_PROTOCOL=saml needs either SSO_SAML_IDP_METADATA_URL, or both "
                "SSO_SAML_IDP_SSO_URL and SSO_SAML_IDP_CERT (or SSO_SAML_IDP_CERT_FILE)."
            )
        names = out["SSO_ATTRIBUTES"]
        advanced = {
            # Reject responses where neither the assertion nor the whole message is
            # signed by the identity provider (python3-saml always requires one).
            "want_assertion_signed": _bool(env, "SSO_SAML_WANT_ASSERTION_SIGNED", True),
            "want_message_signed": _bool(env, "SSO_SAML_WANT_MESSAGE_SIGNED", False),
            "reject_idp_initiated_sso": True,
        }
        sp_cert = _value_or_file(env, "SSO_SAML_SP_CERT")
        sp_key = _value_or_file(env, "SSO_SAML_SP_KEY")
        if bool(sp_cert) != bool(sp_key):
            raise RuntimeError("Set both SSO_SAML_SP_CERT and SSO_SAML_SP_KEY (or their _FILE forms), or neither.")
        if sp_cert:
            advanced.update(
                {
                    "x509cert": sp_cert,
                    "private_key": sp_key,
                    "authn_request_signed": True,
                    # The identity provider may then encrypt what it sends. Require it only if asked.
                    "want_assertion_encrypted": _bool(env, "SSO_SAML_WANT_ASSERTION_ENCRYPTED", False),
                }
            )
        app_settings = {
            "attribute_mapping": {
                "uid": names["uid"],
                "email": names["email"],
                "first_name": names["first_name"],
                "last_name": names["last_name"],
            },
            "idp": idp,
            "advanced": advanced,
        }
        sp_entity_id = env.get("SSO_SAML_SP_ENTITY_ID", "").strip()
        if sp_entity_id:
            app_settings["sp"] = {"entity_id": sp_entity_id}
        org = env.get("SSO_SAML_ORGANIZATION_NAME", "").strip()
        contact = env.get("SSO_SAML_CONTACT_EMAIL", "").strip()
        if org:
            url = env.get("SSO_SAML_ORGANIZATION_URL", "").strip()
            app_settings["organization"] = {"en-US": {"name": org, "displayname": org, "url": url}}
        if contact:
            app_settings["contact_person"] = {
                "technical": {"givenName": org or "Syllabrary administrator", "emailAddress": contact},
                "support": {"givenName": org or "Syllabrary administrator", "emailAddress": contact},
            }
        providers["saml"] = {
            "APPS": [
                {
                    "provider_id": entity_id,
                    "name": out["SSO_BUTTON_LABEL"],
                    "client_id": SSO_SLUG,
                    "settings": app_settings,
                }
            ],
        }
    out["SOCIALACCOUNT_PROVIDERS"] = providers
    if protocol and not out["SSO_ALLOWED_EMAIL_DOMAINS"] and not out["SSO_ALLOW_ANY_DOMAIN"]:
        raise ImproperlyConfigured(
            "Single sign-on (SSO_PROTOCOL) is on, but SSO_ALLOWED_EMAIL_DOMAINS is empty, so anyone the "
            "sign-in service vouches for could get in. Set SSO_ALLOWED_EMAIL_DOMAINS to your email domain "
            "(for example SSO_ALLOWED_EMAIL_DOMAINS=example.edu). If you really mean to allow every domain, "
            "set SSO_ALLOW_ANY_DOMAIN=true instead."
        )
    return out
