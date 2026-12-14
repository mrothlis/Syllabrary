"""The Connections page: every system Syllabrary exchanges data with, in one place.

Each connection says what it is, whether it is working (reusing the Site
check's tests where there is one), when it last ran and what went wrong, and
what an administrator can do about it here: run it now (where that is quick
and safe), upload a CSV file (where there is a CSV route), change its
settings (``syllabrary.connection_settings``) or open the page that already
manages it (Schedule sync, Instructor directory, LMS setup, Site check).
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.conf import settings
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from . import connection_settings as conf
from . import directory, mail, sitecheck, sync_runs
from .models import (
    AuditEvent,
    DirectoryRefresh,
    HealthAlert,
    Heartbeat,
    ScheduleSyncRun,
)

OK, WARN, FAIL, INFO = sitecheck.OK, sitecheck.WARN, sitecheck.FAIL, sitecheck.INFO
LABELS = {OK: "Working", WARN: "Check this", FAIL: "Needs fixing", INFO: "Not in use"}
PILLS = {OK: "pill-published", WARN: "pill-submitted", FAIL: "pill-none", INFO: "pill-draft"}


@dataclass
class Run:
    """The last time a connection ran."""

    when: datetime | None
    outcome: str  # Worked, Failed...
    status: str  # ok, warn, fail, info
    by: str = ""
    detail: str = ""

    @property
    def pill(self) -> str:
        return PILLS[self.status]


@dataclass
class Action:
    """A Run now button: shown when ``available``, otherwise ``reason`` says why not."""

    key: str
    label: str
    available: bool
    reason: str = ""
    note: str = ""


@dataclass
class Connection:
    key: str
    title: str
    system: str  # the other system, as people know it
    purpose: str  # one sentence: what flows, and which way
    status: str = INFO
    summary: str = ""
    last: Run | None = None
    problem: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    uploads: list[str] = field(default_factory=list)  # names of the upload forms on the connection's page
    doc: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return LABELS[self.status]

    @property
    def pill(self) -> str:
        return PILLS[self.status]

    @property
    def url(self) -> str:
        return reverse("syllabrary:connection", args=[self.key])


def _doc(page: str, anchor: str = "") -> str:
    return f"{settings.DOCS_URL}{page}/" + (f"#{anchor}" if anchor else "")


def _first_upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _run_status(status: str) -> str:
    return {"ok": OK, "warning": WARN, "failed": FAIL, "running": INFO}.get(status, INFO)


# --- Class schedule (SIS) ------------------------------------------------------------------


def schedule_run_now() -> Action:
    """Running the sync from the page is safe only when it reads files on this server (no long downloads)."""
    adapter = (settings.SIS_ADAPTER or "csv").strip()
    running = ScheduleSyncRun.objects.filter(
        kind__in=[ScheduleSyncRun.SYNC, ScheduleSyncRun.DOWNLOAD],
        status=ScheduleSyncRun.RUNNING,
        started__gte=timezone.now() - timedelta(hours=ScheduleSyncRun.STALE_AFTER_HOURS),
    ).exists()
    label = "Sync now"
    if running:
        return Action("sync", label, False, "A sync is running now. Wait for it to finish.")
    if adapter == "csv":
        if not settings.SIS_CSV_DIR:
            return Action(
                "sync", label, False, "There is no schedule folder (SIS_CSV_DIR). Upload the CSV files instead."
            )
        return Action("sync", label, True, note="Reads terms.csv and sections.csv from the schedule folder.")
    if adapter == "sql":
        return Action("sync", label, True, note="Reads the terms and sections views in your SIS database.")
    if adapter == "banner_ssb" and settings.BANNER_SSB_SNAPSHOT_DIR:
        if not sync_runs.saved_banner_terms():
            return Action(
                "sync",
                label,
                False,
                "No Banner data is saved yet. The first download runs on the server (download_banner).",
            )
        return Action(
            "sync",
            label,
            True,
            note="Imports the saved copy of Banner's data. Downloading a fresh copy takes longer, so that stays "
            "with the nightly job.",
        )
    return Action(
        "sync",
        label,
        False,
        "Reading the schedule straight from the SIS can take many minutes, longer than a web page can wait. "
        "It runs on its schedule; to run it now, run sync_sis on the server.",
    )


def schedule() -> Connection:
    check = sitecheck.schedule_sync()
    adapter = (settings.SIS_ADAPTER or "csv").strip()
    c = Connection(
        "schedule",
        "Class schedule",
        _first_upper(sync_runs.source_label(adapter)) if adapter != "csv" else "CSV files (no live connection set up)",
        "Terms, courses, sections, meeting times and instructors come in from the student information system.",
        status=check.status,
        summary=check.summary,
        doc=_doc("sis-adapters"),
    )
    if not conf.value("SIS_SYNC_ENABLED"):
        c.status = INFO
        c.summary = "Paused on this page. The nightly sync changes nothing until it is turned back on."
    last = ScheduleSyncRun.objects.first()
    if last:
        c.last = Run(
            last.started,
            f"{last.get_kind_display()}: {last.status_label}",
            FAIL if last.stopped else _run_status(last.status),
            last.username,
            f"{last.sections} sections, {last.new} new, {last.changed} changed, {last.dropped} no longer listed"
            if last.status != ScheduleSyncRun.FAILED
            else "",
        )
        if last.status == ScheduleSyncRun.FAILED:
            c.problem = last.error[:500]
    if sync_runs.automatic_sync_on():
        c.links.append(("Schedule sync page", reverse("syllabrary:schedule_sync")))
    c.links.append(("Import schedule page", reverse("syllabrary:import_schedule")))
    c.links.append(("Site check", reverse("syllabrary:site_check") + "#check-sync"))
    c.actions.append(schedule_run_now())
    c.uploads.append("schedule")
    return c


# --- Instructor directory -----------------------------------------------------------------


def instructor_directory() -> Connection:
    info = directory.status()
    c = Connection(
        "directory",
        "Instructor directory",
        info["description"] or "The IT department's table of instructors",
        "Each instructor's ID, email and sign-in ID come from IT staff, so single sign-on finds the right instructor.",
        doc=_doc("instructor-directory"),
    )
    last = info["last"]
    if last:
        c.last = Run(
            last.started,
            last.get_status_display(),
            _run_status(last.status),
            last.username or last.trigger,
            f"{last.rows} people read, {last.linked} instructors matched" if last.status != "failed" else "",
        )
        if last.status == DirectoryRefresh.FAILED:
            c.problem = last.error[:500]
    if info["problem"]:
        c.problem = info["problem"]
    if not info["on"] and not info["people"]:
        c.status, c.summary = INFO, "Not set up. Upload a CSV file below, or ask IT for a nightly feed."
    elif c.problem:
        c.status, c.summary = FAIL, "The last refresh failed."
    elif info["to_review"]:
        c.status = WARN
        c.summary = (
            f"{info['people']} people. {info['teaching_matched']} of {info['teaching']} current instructors "
            f"matched; {info['to_review']} to review."
        )
    else:
        c.status = OK
        c.summary = (
            f"{info['people']} people. {info['teaching_matched']} of {info['teaching']} current instructors matched."
        )
    if info["on"] and not conf.value("INSTRUCTOR_DIRECTORY_ENABLED"):
        c.status = INFO if c.status == OK else c.status
        c.summary = "Automatic refresh is paused. " + c.summary
    c.links.append(("Instructor directory page", reverse("syllabrary:instructor_directory")))
    c.actions.append(
        Action(
            "refresh",
            "Refresh now",
            info["on"],
            "" if info["on"] else "No directory source is set up on the server (INSTRUCTOR_DIRECTORY_SOURCE).",
        )
    )
    c.uploads.append("directory")
    c.extra = info
    return c


# --- Departments ----------------------------------------------------------------------------


def departments() -> Connection:
    from integrations.departments.registry import source_name

    from . import departments as dept

    info = dept.status()
    name = info["name"]
    off = name in ("", "off", "none", "manual")
    c = Connection(
        "departments",
        "Departments and colleges",
        info["description"] or ("Set by hand" if off else "The official department table"),
        "Which department and college own each subject (or one course), for chairs, the compliance dashboard "
        "and shared syllabus text. The table only fills gaps; choices made on the Departments page always win.",
        doc=_doc("departments"),
    )
    last = info["last"]
    if last:
        c.last = Run(
            last.started,
            last.get_status_display(),
            _run_status(last.status),
            last.username or last.trigger,
            f"{last.rows} rows read, {last.subjects_added} subjects and {last.courses_added} courses added"
            if last.status != "failed"
            else "",
        )
        if last.status == "failed":
            c.problem = last.error[:500]
    if info["problem"]:
        c.problem = info["problem"]
    if not info["departments"]:
        c.status, c.summary = INFO, "No departments yet. Upload a CSV file below, or add them on the Departments page."
    elif c.problem:
        c.status, c.summary = FAIL, "The department table could not be read."
    elif info["unassigned"]:
        c.status = WARN
        c.summary = (
            f"{info['departments']} departments. {_count(info['unassigned'], 'course')} "
            f"({_count(info['unassigned_sections'], 'section')}) without a department yet."
        )
    else:
        c.status = OK
        c.summary = f"{info['departments']} departments. Every current course has a department."
    if info["differs"]:
        c.summary += f" {_count(info['differs'], 'place')} where your choice differs from the official table (kept)."
    c.links.append(("Departments page", reverse("syllabrary:departments")))
    live_banner = info["on"] and not info.get("page_refresh", True)
    if live_banner:
        reason = (
            "Reading the whole course catalog from Banner takes many minutes, so it runs with the nightly "
            "schedule sync (or run sync_departments on the server)."
        )
    elif not info["on"]:
        reason = (
            "No department table is set up on the server (DEPARTMENT_SOURCE)."
            if off or source_name() != "sis"
            else "The SIS adapter in use can't say which department owns a subject."
        )
    else:
        reason = ""
    c.actions.append(Action("refresh_departments", "Refresh now", info["on"] and not live_banner, reason))
    c.uploads.append("departments")
    c.extra = info
    return c


# --- Single sign-on ------------------------------------------------------------------------------


def sso(request=None) -> Connection:
    from allauth.socialaccount.models import SocialAccount

    check = sitecheck.sso()
    c = Connection(
        "sso",
        "Single sign-on",
        f"Single sign-on ({settings.SSO_PROTOCOL.upper()})" if settings.SSO_ENABLED else "Single sign-on",
        "People sign in with their institutional account; the sign-in service says who they are and which groups they are in.",
        status=check.status,
        summary=check.summary,
        doc=_doc("single-sign-on"),
    )
    if settings.SSO_ENABLED:
        latest = SocialAccount.objects.exclude(last_login=None).order_by("-last_login").first()
        failed = AuditEvent.objects.filter(event__in=["auth.sso_refused", "auth.sso_failed"]).order_by("-time").first()
        if latest and (failed is None or latest.last_login >= failed.time):
            c.last = Run(latest.last_login, "Someone signed in", OK)
        elif failed:
            c.last = Run(failed.time, "A sign-in was refused", WARN, failed.username, failed.object_repr)
        c.summary += f" {SocialAccount.objects.count()} accounts linked to single sign-on."
        if not conf.value("SSO_ALLOWED_EMAIL_DOMAINS") and not settings.SSO_ALLOW_ANY_DOMAIN:
            c.status, c.problem = FAIL, "No allowed email domains."
        if request is not None:
            slug = settings.SSO_SLUG
            if settings.SSO_PROTOCOL == "saml":
                c.extra["urls"] = [
                    ("Metadata", request.build_absolute_uri(f"/sso/saml/{slug}/metadata/")),
                    ("Assertion consumer service (ACS)", request.build_absolute_uri(f"/sso/saml/{slug}/acs/")),
                ]
            else:
                c.extra["urls"] = [
                    ("Redirect URI", request.build_absolute_uri(f"/sso/oidc/{slug}/login/callback/")),
                ]
    # The admin page is there only when sign-in is set up.
    with contextlib.suppress(NoReverseMatch):
        c.links.append(("Single sign-on links (admin)", reverse("admin:socialaccount_socialaccount_changelist")))
    return c


# --- LMS ---------------------------------------------------------------------------------------


def lms() -> Connection:
    from integrations.models import LTIContextLink, LTIPlatform

    platforms = list(LTIPlatform.objects.all())
    active = [p for p in platforms if p.active]
    c = Connection(
        "lms",
        "Learning management system",
        ", ".join(p.name for p in active) or "LTI 1.3 or plain links",
        "Courses in the LMS open their section's syllabus: by LTI 1.3 launch (the LMS says which course), or by "
        "a plain link per section.",
        doc=_doc("lms-lti"),
    )
    launches = [p.last_launch_at for p in active if p.last_launch_at]
    refused = AuditEvent.objects.filter(event__in=["lti.launch_refused", "lti.link_refused"]).order_by("-time").first()
    if launches:
        c.last = Run(max(launches), "Last launch from the LMS", OK)
    if refused and (not launches or refused.time > max(launches)):
        c.last = Run(refused.time, "A launch was refused", WARN, refused.username, refused.object_repr)
    if not platforms:
        c.status = INFO
        c.summary = "No LTI connection. Plain links per section work without one (see the LMS setup page)."
    elif not active:
        c.status, c.summary = INFO, f"{len(platforms)} LTI connection(s), all turned off."
    else:
        unmapped = [p.name for p in active if not p.mapping_source]
        c.status = WARN if unmapped else OK
        c.summary = (
            f"{len(active)} active LTI connection(s). {LTIContextLink.objects.count()} LMS courses linked to sections."
        )
        if unmapped:
            c.summary += f" No course mapping on {', '.join(unmapped)}: instructors pick their sections by hand."
    c.links.append(("LMS setup page", reverse("lti:setup")))
    c.links.append(("Add an LTI connection (admin)", reverse("admin:integrations_ltiplatform_add")))
    c.extra = {"platforms": platforms}
    return c


# --- Email -------------------------------------------------------------------------------------


def email() -> Connection:
    check = sitecheck.email()
    c = Connection(
        "email",
        "Email",
        f"Mail relay {settings.EMAIL_HOST}" if settings.EMAIL_HOST else "Your institution's mail relay (SMTP)",
        "Syllabrary sends health alerts (and test emails) out through your institution's mail relay.",
        status=check.status,
        summary=check.summary,
        doc=_doc("site-health", "email"),
    )
    sent = AuditEvent.objects.filter(event__in=["health.alert_sent", "email.test_sent"]).order_by("-time").first()
    if sent:
        c.last = Run(
            sent.time, "Alert sent" if sent.event == "health.alert_sent" else "Test email sent", OK, sent.username
        )
    if not conf.value("HEALTH_ALERTS_ENABLED"):
        c.summary = "Health alert emails are paused. " + c.summary
        c.status = WARN if c.status == OK else c.status
    c.actions.append(
        Action(
            "test_email",
            "Send me a test email",
            mail.configured(),
            "" if mail.configured() else "Email isn't set up on the server yet (EMAIL_HOST).",
        )
    )
    c.links.append(("Site check", reverse("syllabrary:site_check") + "#check-email"))
    c.links.append(("Alert history (admin)", reverse("admin:syllabrary_healthalert_changelist")))
    return c


# --- Scheduled jobs ----------------------------------------------------------------------------


@dataclass
class Job:
    name: str  # the manage.py command
    what: str
    when: str  # when it is expected to run
    last: Run | None = None
    action: Action | None = None
    doc: str = ""


def _beat_run(key: str, ok_text: str) -> Run | None:
    beat = Heartbeat.get(key)
    if beat is None:
        return None
    return Run(beat.last, ok_text if beat.ok else "Problems found", OK if beat.ok else WARN, detail=beat.detail)


def jobs() -> tuple[Connection, list[Job]]:
    sync_at = conf.value("SIS_SYNC_TIME")
    last_sync = ScheduleSyncRun.objects.filter(kind=ScheduleSyncRun.SYNC).first()
    last_download = ScheduleSyncRun.objects.filter(kind=ScheduleSyncRun.DOWNLOAD).first()
    last_refresh = DirectoryRefresh.objects.first()
    rows = [
        Job(
            "sync_sis",
            "Brings in the class schedule, then refreshes the instructor directory.",
            f"Nightly at {sync_at}" if sync_at else "Nightly",
            Run(last_sync.started, last_sync.status_label, _run_status(last_sync.status), last_sync.username)
            if last_sync
            else None,
            schedule_run_now(),
            _doc("sis-adapters"),
        ),
    ]
    if settings.SIS_ADAPTER == "banner_ssb" and settings.BANNER_SSB_SNAPSHOT_DIR:
        rows.append(
            Job(
                "download_banner",
                "Saves a fresh copy of Banner's class search (sync_sis also does this first).",
                "Optional, before the nightly sync",
                Run(last_download.started, last_download.status_label, _run_status(last_download.status))
                if last_download
                else None,
                Action("download", "Run now", False, "Downloads take too long for a web page; run it on the server."),
                _doc("sis-adapters"),
            )
        )
    rows += [
        Job(
            "sync_directory",
            "Refreshes the instructor directory (sync_sis runs it after every sync).",
            "With the nightly sync",
            Run(last_refresh.started, last_refresh.get_status_display(), _run_status(last_refresh.status))
            if last_refresh
            else None,
            None,
            _doc("instructor-directory"),
        ),
        Job(
            "check_health",
            "Checks the sync, backups, certificate, database and audit trail, and emails alerts.",
            "Every hour",
            _beat_run(Heartbeat.HEALTH_CHECK, "No problems"),
            Action("check_health", "Check now", True),
            _doc("site-health"),
        ),
        Job(
            "record_backup",
            "Run by the backup job afterwards, so Syllabrary knows backups happen.",
            "Nightly, after the backup"
            if conf.value("BACKUP_MAX_AGE_HOURS")
            else "Not checked (your platform makes backups)",
            _beat_run(Heartbeat.BACKUP, "Backup recorded"),
            None,
            _doc("site-health", "check-backups"),
        ),
        Job(
            "verify_audit_log",
            "Checks that nobody changed the audit trail in the database (check_health does this daily).",
            "Daily, with check_health",
            _beat_run(Heartbeat.AUDIT_VERIFIED, "Verified"),
            None,
            _doc("security"),
        ),
        Job(
            "prune_audit_log",
            "Removes audit events older than the retention period.",
            f"Nightly (keeps {settings.AUDIT_RETENTION_DAYS} days)"
            if settings.AUDIT_RETENTION_DAYS
            else "Not needed: every event is kept",
            None,
            None,
            _doc("security"),
        ),
    ]
    health_row = next(j for j in rows if j.name == "check_health")
    health = sitecheck.health_job()
    c = Connection(
        "jobs",
        "Scheduled jobs",
        "Cron, systemd timers or Task Scheduler on the server",
        "The jobs your server runs on a schedule, when each last reported in, and the times Syllabrary expects.",
        status=health.status,
        summary=health.summary,
        doc=_doc("site-health", "check-health-job"),
    )
    c.last = health_row.last
    c.links.append(("Site check", reverse("syllabrary:site_check")))
    c.links.append(("Active alerts (admin)", reverse("admin:syllabrary_healthalert_changelist")))
    c.extra = {"alerts": HealthAlert.objects.filter(active=True).count()}
    return c, rows


# --- All of them ---------------------------------------------------------------------------


KEYS = ["schedule", "directory", "departments", "sso", "lms", "email", "jobs"]


def get(key: str, request=None) -> Connection:
    if key == "schedule":
        return schedule()
    if key == "directory":
        return instructor_directory()
    if key == "departments":
        return departments()
    if key == "sso":
        return sso(request)
    if key == "lms":
        return lms()
    if key == "email":
        return email()
    if key == "jobs":
        return jobs()[0]
    raise KeyError(key)


def all_connections(request=None) -> list[Connection]:
    return [get(k, request) for k in KEYS]


def recent_changes(key: str, limit: int = 10):
    """Setting changes made on the Connections page for one connection, newest first."""
    names = [s.name for s in conf.for_connection(key)]
    events = AuditEvent.objects.filter(
        event__in=["connection.setting_changed", "connection.setting_reset", "connection.run", "connection.upload"]
    ).order_by("-time")[:300]
    out = []
    for e in events:
        if e.details.get("connection") == key or e.details.get("setting") in names:
            out.append(e)
        if len(out) >= limit:
            break
    return out
