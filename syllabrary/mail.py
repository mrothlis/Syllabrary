"""Outgoing email: one place that knows whether email is set up and who gets alerts.

Everything Syllabrary emails (health alerts today; faculty reminders could use
the same path later) goes through ``send()``. It never raises: a mail relay
that is down must not break the page or job that wanted to send, so it logs
the problem and returns False.

Email is "set up" when EMAIL_HOST names a mail relay, or when EMAIL_BACKEND is
something other than SMTP (for example the console backend on a test copy).
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives

from . import connection_settings as conf

log = logging.getLogger(__name__)

SMTP_BACKEND = "django.core.mail.backends.smtp.EmailBackend"


def configured() -> bool:
    if settings.EMAIL_BACKEND != SMTP_BACKEND:
        return True
    return bool(settings.EMAIL_HOST)


def sender_set() -> bool:
    """False while DEFAULT_FROM_EMAIL is still the placeholder, which most relays refuse."""
    return not sender().endswith("@localhost")


def sender() -> str:
    """DEFAULT_FROM_EMAIL, or the sender address set on the Connections page."""
    return conf.value("DEFAULT_FROM_EMAIL")


def alert_recipients() -> list[str]:
    """ALERT_EMAILS, or else every active superuser who has an email address."""
    chosen = conf.value("ALERT_EMAILS")
    if chosen:
        return list(dict.fromkeys(chosen))
    emails = (
        get_user_model()
        .objects.filter(is_superuser=True, is_active=True)
        .exclude(email="")
        .order_by("pk")
        .values_list("email", flat=True)
    )
    return list(dict.fromkeys(emails))


def site_url(request=None) -> str:
    """The site's address without a trailing slash, for links in emails.

    SYLLABRARY_SITE_URL, else the request's own address, else https:// and the
    first real name in DJANGO_ALLOWED_HOSTS. Empty when none of those is known.
    """
    if settings.SITE_URL:
        return settings.SITE_URL
    if request is not None:
        try:
            return f"{request.scheme}://{request.get_host()}"
        except Exception as exc:  # DisallowedHost
            log.debug("site_url: request host not allowed (%s)", exc)
    for host in settings.ALLOWED_HOSTS:
        host = host.lstrip(".")
        if host and host != "*" and host not in ("localhost", "127.0.0.1", "[::1]"):
            return f"https://{host}"
    return ""


def site_host() -> str:
    return urlsplit(site_url()).hostname or ""


def send(to, subject: str, text: str, html: str | None = None, reply_to=None) -> bool:
    """Send one email to a list of addresses. Returns True if the relay took it."""
    to = [a for a in (to or []) if a]
    if not to:
        log.warning("email not sent (no recipients): %s", subject)
        return False
    if not configured():
        log.warning("email not sent (EMAIL_HOST is not set): %s", subject)
        return False
    message = EmailMultiAlternatives(
        subject=settings.EMAIL_SUBJECT_PREFIX + subject,
        body=text,
        from_email=sender(),
        to=to,
        reply_to=list(reply_to or []),
    )
    if html:
        message.attach_alternative(html, "text/html")
    try:
        message.send()
    except Exception as exc:  # the relay refused, timed out, or isn't reachable
        log.error("email not sent: %s (%s: %s)", subject, type(exc).__name__, exc)
        return False
    log.info("email sent to %d recipient(s): %s", len(to), subject)
    return True


def test_body() -> str:
    site = site_url()
    return (
        f"This is a test email from Syllabrary{' at ' + site if site else ''}.\n\n"
        "If you can read it, email works: health alerts will reach you.\n"
    )
