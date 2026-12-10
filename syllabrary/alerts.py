"""Health alerts: email administrators when check_health finds a problem.

Each problem is emailed when it first appears, again every ALERT_REPEAT_HOURS
while it lasts, and once more when it is fixed. HealthAlert rows remember
what was sent, so an hourly job doesn't send the same email every hour.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from . import audit, mail, sitecheck
from . import connection_settings as conf
from .models import HealthAlert, Heartbeat


@dataclass
class Outcome:
    problems: list = field(default_factory=list)  # every current problem (sitecheck.Check)
    new: list = field(default_factory=list)
    repeated: list = field(default_factory=list)
    fixed: list = field(default_factory=list)  # HealthAlert rows that were active and are now fine
    sent: bool = False
    recipients: int = 0

    @property
    def to_send(self) -> bool:
        return bool(self.new or self.repeated or self.fixed)


def verify_audit_if_due(force: bool = False) -> None:
    """Check the audit trail's hash chain once a day (it reads every event)."""
    beat = Heartbeat.get(Heartbeat.AUDIT_VERIFIED)
    if not force and beat is not None and timezone.now() - beat.last < sitecheck.AUDIT_VERIFY_EVERY:
        return
    count, problems = audit.verify_chain()
    detail = f"{count} events, chain intact" if not problems else f"{len(problems)} problem(s): {problems[0]}"
    Heartbeat.beat(Heartbeat.AUDIT_VERIFIED, ok=not problems, detail=detail)


def compose(outcome: Outcome) -> tuple[str, str]:
    site = mail.site_url()
    count = len(outcome.problems)
    if count:
        subject = f"{count} problem{'s' if count != 1 else ''} need{'s' if count == 1 else ''} attention"
        if outcome.new:
            subject += ": " + ", ".join(c.title for c in outcome.new)
    else:
        subject = "Fixed: " + ", ".join(a.title for a in outcome.fixed)
    lines = [
        f"Syllabrary{' at ' + site if site else ''} checked itself at "
        f"{timezone.localtime():%Y-%m-%d %H:%M} ({settings.TIME_ZONE}).",
        "",
    ]
    if count:
        lines.append("Problems:")
        lines.append("")
        new_keys = {c.key for c in outcome.new}
        for c in outcome.problems:
            tag = "NEW" if c.key in new_keys else "STILL A PROBLEM"
            lines.append(f"{tag}: {c.title} ({c.label})")
            lines.append(f"  {c.summary}")
            lines.append(f"  How to fix it: {c.doc}")
            lines.append("")
    if outcome.fixed:
        lines.append("Fixed since the last alert:")
        lines += [f"  {a.title}" for a in outcome.fixed]
        lines.append("")
    if site:
        lines.append(f"Every check: {site}{reverse('syllabrary:site_check')}")
    lines.append("")
    lines.append(
        f"While a problem lasts this email comes again every {conf.value('ALERT_REPEAT_HOURS')} hours. "
        "You get it because your address is in ALERT_EMAILS, or you are a Syllabrary superuser."
    )
    return subject, "\n".join(lines)


def process(problems: list, now=None, send: bool = True) -> Outcome:
    """Compare today's problems with the alerts already sent, and email what changed."""
    now = now or timezone.now()
    repeat = timedelta(hours=max(1, conf.value("ALERT_REPEAT_HOURS")))
    outcome = Outcome(problems=problems)
    active = {a.key: a for a in HealthAlert.objects.filter(active=True)}
    seen = set()
    for check in problems:
        seen.add(check.key)
        row = active.get(check.key)
        if row is None:
            HealthAlert.objects.update_or_create(
                key=check.key,
                defaults={
                    "title": check.title,
                    "detail": check.summary,
                    "first_seen": now,
                    "last_seen": now,
                    "last_sent": None,
                    "active": True,
                    "resolved": None,
                },
            )
            outcome.new.append(check)
        else:
            row.title, row.detail, row.last_seen = check.title, check.summary, now
            row.save(update_fields=["title", "detail", "last_seen"])
            if row.last_sent is None or now - row.last_sent >= repeat:
                outcome.repeated.append(check)
    for key, row in active.items():
        if key not in seen:
            row.active, row.resolved = False, now
            row.save(update_fields=["active", "resolved"])
            if row.last_sent is not None:  # only say "fixed" about something we told people about
                outcome.fixed.append(row)
    if not send or not outcome.to_send or not conf.value("HEALTH_ALERTS_ENABLED"):
        return outcome
    recipients = mail.alert_recipients()
    outcome.recipients = len(recipients)
    subject, body = compose(outcome)
    outcome.sent = mail.send(recipients, subject, body)
    if outcome.sent:
        keys = [c.key for c in outcome.new + outcome.repeated]
        HealthAlert.objects.filter(key__in=keys).update(last_sent=now)
        audit.record(
            "health.alert_sent",
            new=",".join(c.key for c in outcome.new),
            repeated=",".join(c.key for c in outcome.repeated),
            fixed=",".join(a.key for a in outcome.fixed),
            recipients=len(recipients),
        )
    return outcome


def run(send: bool = True, force_audit: bool = False) -> Outcome:
    verify_audit_if_due(force=force_audit)
    problems = [c for c in sitecheck.alert_checks() if c.alert and c.is_problem]
    outcome = process(problems, send=send)
    Heartbeat.beat(Heartbeat.HEALTH_CHECK, ok=not problems, detail=f"{len(problems)} problem(s)")
    return outcome
