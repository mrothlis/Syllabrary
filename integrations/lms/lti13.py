"""LTI 1.3 message handling, written directly on PyJWT.

PyLTI1p3, the usual Python library, has had no release since November 2022,
so Syllabrary implements the small part of the 1EdTech LTI 1.3 Core and Deep
Linking 2.0 specifications it needs: OIDC third-party login, id_token
validation, and signing a Deep Linking response. Everything here is the same
for every LMS; differences between institutions live in the LTIPlatform registration.
"""

from __future__ import annotations

import json
import secrets
import time
import urllib.request
from datetime import timedelta

import jwt
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from integrations.models import LTIPlatform, LTIState

from .base import LaunchContext
from .keys import signing_key

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
DL_CLAIM = "https://purl.imsglobal.org/spec/lti-dl/claim/"
RESOURCE_LINK = "LtiResourceLinkRequest"
DEEP_LINKING = "LtiDeepLinkingRequest"
STATE_MAX_AGE = timedelta(minutes=10)
JWKS_CACHE_SECONDS = 3600
JWKS_MAX_BYTES = 1024 * 1024
CLOCK_LEEWAY = 60


class LTIError(Exception):
    """A launch that must be refused. The message is safe to show the user."""


# --- OIDC login ------------------------------------------------------------------


def find_platform(issuer: str, client_id: str = "") -> LTIPlatform:
    qs = LTIPlatform.objects.filter(active=True, issuer=issuer)
    if client_id:
        qs = qs.filter(client_id=client_id)
    platforms = list(qs[:2])
    if not platforms:
        raise LTIError("This LMS is not registered with Syllabrary. Ask your Syllabrary administrator to add it.")
    if len(platforms) > 1:
        raise LTIError("Several registrations match this LMS; the LMS must send its client ID.")
    return platforms[0]


def begin_login(platform: LTIPlatform) -> LTIState:
    LTIState.objects.filter(created__lt=timezone.now() - STATE_MAX_AGE).delete()
    return LTIState.objects.create(platform=platform, state=secrets.token_urlsafe(32), nonce=secrets.token_urlsafe(32))


def auth_params(platform: LTIPlatform, state: LTIState, redirect_uri: str, data) -> dict:
    params = {
        "scope": "openid",
        "response_type": "id_token",
        "response_mode": "form_post",
        "prompt": "none",
        "client_id": platform.client_id,
        "redirect_uri": redirect_uri,
        "login_hint": data.get("login_hint", ""),
        "state": state.state,
        "nonce": state.nonce,
    }
    if data.get("lti_message_hint"):
        params["lti_message_hint"] = data["lti_message_hint"]
    return params


# --- Launch validation ----------------------------------------------------------


def _fetch_jwks(url: str) -> dict:
    # Only https (plain http only while developing with DJANGO_DEBUG=true): the
    # keys decide which launches are trusted, so they must not be readable or
    # changeable on the way. Never file:// or other schemes urllib would follow.
    allowed = ("https://", "http://") if settings.DEBUG else ("https://",)
    if not url.lower().startswith(allowed):
        raise ValueError("The key set URL must start with https://")
    req = urllib.request.Request(  # noqa: S310 (scheme checked above)
        url, headers={"Accept": "application/json", "User-Agent": "Syllabrary-LTI"}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 (admin-configured https URL)
        body = resp.read(JWKS_MAX_BYTES + 1)
    if len(body) > JWKS_MAX_BYTES:
        raise ValueError("The key set is larger than 1 MB; that is not a real key set.")
    return json.loads(body)


def platform_key(platform: LTIPlatform, kid: str | None):
    """The platform's public key for kid, refetching the key set once if the kid is new."""
    cache_key = f"lti-jwks:{platform.pk}:{platform.key_set_url}"
    for attempt in range(2):
        jwks = cache.get(cache_key) if attempt == 0 else None
        if jwks is None:
            try:
                jwks = _fetch_jwks(platform.key_set_url)
            except (OSError, ValueError) as exc:
                raise LTIError("Could not fetch the LMS's public keys.") from exc
            cache.set(cache_key, jwks, JWKS_CACHE_SECONDS)
        keys = jwks.get("keys", [])
        match = [k for k in keys if k.get("kid") == kid] if kid else keys[:1]
        if match:
            return jwt.PyJWK(match[0], algorithm="RS256").key
    raise LTIError("The launch was signed with a key the LMS does not publish.")


def validate_launch(id_token: str, state_value: str, cookie_state: str | None) -> tuple[LTIPlatform, dict]:
    """Check an LTI 1.3 id_token completely; return its platform and claims."""
    if not id_token or not state_value:
        raise LTIError("The launch is missing its id_token or state.")
    if cookie_state is not None and not secrets.compare_digest(cookie_state, state_value):
        raise LTIError("The launch state does not match this browser. Try opening the link again.")
    state = (
        LTIState.objects.select_related("platform")
        .filter(state=state_value, created__gte=timezone.now() - STATE_MAX_AGE)
        .first()
    )
    if state is None:
        raise LTIError("This launch has expired or was already used. Open the link from your course again.")
    state.delete()  # single use, whatever happens next
    platform = state.platform

    try:
        header = jwt.get_unverified_header(id_token)
    except jwt.PyJWTError as exc:
        raise LTIError("The launch token is not a valid JWT.") from exc
    if header.get("alg") != "RS256":
        raise LTIError("The launch token must be signed with RS256.")
    key = platform_key(platform, header.get("kid"))
    try:
        claims = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=platform.client_id,
            issuer=platform.issuer,
            leeway=CLOCK_LEEWAY,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
        )
    except jwt.PyJWTError as exc:
        raise LTIError(f"The launch token was refused: {exc}") from exc

    aud = claims["aud"]
    if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != platform.client_id:
        raise LTIError("The launch token names several audiences but not Syllabrary as the authorized party.")
    if not secrets.compare_digest(str(claims.get("nonce", "")), state.nonce):
        raise LTIError("The launch nonce does not match.")
    if claims.get(CLAIM + "version") != "1.3.0":
        raise LTIError("Only LTI 1.3 launches are supported.")
    deployment = claims.get(CLAIM + "deployment_id", "")
    if not deployment or not platform.accepts_deployment(deployment):
        raise LTIError("This LMS deployment is not registered with Syllabrary.")
    message_type = claims.get(CLAIM + "message_type")
    if message_type == RESOURCE_LINK:
        if not (claims.get(CLAIM + "resource_link") or {}).get("id"):
            raise LTIError("The launch has no resource link.")
    elif message_type == DEEP_LINKING:
        if not (claims.get(DL_CLAIM + "deep_linking_settings") or {}).get("deep_link_return_url"):
            raise LTIError("The Deep Linking request has no return URL.")
    else:
        raise LTIError("Syllabrary does not handle this kind of LTI message.")
    return platform, claims


def launch_context(platform: LTIPlatform, claims: dict) -> LaunchContext:
    context = claims.get(CLAIM + "context") or {}
    lis = claims.get(CLAIM + "lis") or {}
    return LaunchContext(
        issuer=platform.issuer,
        deployment_id=claims.get(CLAIM + "deployment_id", ""),
        context_id=str(context.get("id", "")),
        context_label=str(context.get("label", "")),
        context_title=str(context.get("title", "")),
        lis_course_section_sourcedid=str(lis.get("course_section_sourcedid") or ""),
        lis_course_offering_sourcedid=str(lis.get("course_offering_sourcedid") or ""),
        roles=tuple(claims.get(CLAIM + "roles") or ()),
        custom={str(k): str(v) for k, v in (claims.get(CLAIM + "custom") or {}).items()},
        message_type=claims.get(CLAIM + "message_type", ""),
    )


# --- Deep Linking response -------------------------------------------------------


def deep_linking_response(platform: LTIPlatform, claims: dict, items: list[dict]) -> str:
    """A signed LtiDeepLinkingResponse JWT carrying the chosen content items."""
    settings_claim = claims[DL_CLAIM + "deep_linking_settings"]
    now = int(time.time())
    payload = {
        "iss": platform.client_id,
        "aud": platform.issuer,
        "iat": now,
        "exp": now + 300,
        "nonce": secrets.token_urlsafe(16),
        CLAIM + "message_type": "LtiDeepLinkingResponse",
        CLAIM + "version": "1.3.0",
        CLAIM + "deployment_id": claims[CLAIM + "deployment_id"],
        DL_CLAIM + "content_items": items,
    }
    if settings_claim.get("data"):
        payload[DL_CLAIM + "data"] = settings_claim["data"]
    key = signing_key()
    return jwt.encode(payload, key.private_key, algorithm="RS256", headers={"kid": key.kid})
