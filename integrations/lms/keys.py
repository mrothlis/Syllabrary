"""The tool's RSA key pair, kept in the database and created on first use.

Rotating (admin, LTI tool keys, "Create a new signing key") makes a new key
active and keeps the old ones published, so an LMS can still check messages
signed just before. Once nothing signed with an old key can still be in use,
retire it (admin action, or ``manage.py retire_lti_keys``): it is deleted, so
it leaves the published key set and its private half is gone for good.
"""

from __future__ import annotations

import json
import secrets
from datetime import timedelta

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.utils import timezone
from jwt.algorithms import RSAAlgorithm

from integrations.models import LTIKey


def create_key() -> LTIKey:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    LTIKey.objects.filter(active=True).update(active=False)
    return LTIKey.objects.create(kid=secrets.token_hex(16), private_key=pem)


# Deep Linking responses expire after 5 minutes and LMSs cache key sets for
# hours at most, so a month leaves a wide margin.
RETIRE_AFTER_DAYS = 30


def retire_keys(days: int = RETIRE_AFTER_DAYS) -> list[str]:
    """Delete inactive keys that were replaced more than ``days`` days ago; return their kids.

    A key counts as replaced when the next newer key was created. The active
    key, and inactive keys replaced recently, are kept.
    """
    cutoff = timezone.now() - timedelta(days=days)
    keys = list(LTIKey.objects.order_by("created"))
    gone = []
    for older, newer in zip(keys, keys[1:], strict=False):
        if not older.active and newer.created < cutoff:
            gone.append(older.kid)
    LTIKey.objects.filter(kid__in=gone, active=False).delete()
    return gone


def signing_key() -> LTIKey:
    return LTIKey.objects.filter(active=True).first() or create_key()


def public_jwks() -> dict:
    """Every stored key's public half, so messages signed before a rotation still verify."""
    if not LTIKey.objects.exists():
        create_key()
    keys = []
    for key in LTIKey.objects.all():
        private = serialization.load_pem_private_key(key.private_key.encode(), password=None)
        jwk = json.loads(RSAAlgorithm.to_jwk(private.public_key()))
        jwk.update({"kid": key.kid, "alg": "RS256", "use": "sig"})
        keys.append(jwk)
    return {"keys": keys}
