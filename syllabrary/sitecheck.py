"""The Site check page and the hourly health alerts.

Each check looks at one setting or job and says green ("ok"), yellow
("warn"), red ("fail") or gray ("info": not used on this site). Checks marked
``alert`` are also what ``manage.py check_health`` emails administrators
about. Each one links to its own part of docs/site-health.md.
"""

from __future__ import annotations

import logging
import os
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django.utils import dateformat, timezone

from . import connection_settings as conf
from . import mail, release, sync_runs, updates
from .models import Heartbeat, ScheduleSyncRun, SiteSettings

log = logging.getLogger(__name__)

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
LABELS = {OK: "Good", WARN: "Check this", FAIL: "Needs fixing", INFO: "Not used"}
# How often check_health is expected to run (hourly), with room to spare.
HEALTH_CHECK_LATE = timedelta(hours=3)
# check_health verifies the audit trail once a day; older than this is a warning.
AUDIT_VERIFY_EVERY = timedelta(hours=20)
AUDIT_VERIFY_LATE = timedelta(days=3)
# The update job runs weekly; a little over a week late is worth a look.
UPDATE_JOB_LATE = timedelta(days=9)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


@dataclass
class Check:
    key: str
    title: str
    status: str
    summary: str
    link: str = ""
    link_text: str = ""
    alert: bool = False  # check_health emails about it when it is red (or yellow, for some)

    @property
    def label(self) -> str:
        return LABELS[self.status]

    @property
    def doc(self) -> str:
        return f"{settings.DOCS_URL}site-health/#check-{self.key}"

    @property
    def is_problem(self) -> bool:
        return self.status in (FAIL, WARN)


def _ago(when) -> str:
    seconds = int((timezone.now() - when).total_seconds())
    if seconds < 3600:
        n, unit = max(1, seconds // 60), "minute"
    elif seconds < 2 * 86400:
        n, unit = seconds // 3600, "hour"
    else:
        n, unit = seconds // 86400, "day"
    return f"{n} {unit}{'s' if n != 1 else ''} ago"


# --- Settings --------------------------------------------------------------------


def debug() -> Check:
    if settings.DEBUG:
        return Check(
            "debug",
            "Debug mode",
            FAIL,
            "DJANGO_DEBUG is on. Error pages show settings and code to anyone. Turn it off on any server "
            "people other than you can reach.",
        )
    return Check("debug", "Debug mode", OK, "DJANGO_DEBUG is off.")


def secret_key() -> Check:
    key = settings.SECRET_KEY or ""
    if key.startswith(("insecure-", "change-me")) or len(key) < 32:
        return Check(
            "secret-key",
            "Secret key",
            FAIL,
            "DJANGO_SECRET_KEY is the built-in development value or too short. Anyone who knows it can sign in "
            "as anyone. Set a long random one.",
        )
    return Check("secret-key", "Secret key", OK, f"Set ({len(key)} characters). It is never shown.")


def allowed_hosts() -> Check:
    hosts = settings.ALLOWED_HOSTS
    if "*" in hosts:
        return Check(
            "allowed-hosts",
            "Allowed web addresses",
            FAIL,
            "DJANGO_ALLOWED_HOSTS includes *, so the site answers to any name. List only your site's address.",
        )
    real = [h for h in hosts if h not in LOCAL_HOSTS]
    if not real:
        return Check(
            "allowed-hosts",
            "Allowed web addresses",
            WARN,
            "Only this computer (localhost) is allowed. Add your site's address to DJANGO_ALLOWED_HOSTS before "
            "anyone else uses it.",
        )
    return Check("allowed-hosts", "Allowed web addresses", OK, "The site answers to: " + ", ".join(real) + ".")


def https(request=None) -> Check:
    if request is not None and request.is_secure():
        if not settings.SESSION_COOKIE_SECURE:
            return Check(
                "https",
                "HTTPS",
                WARN,
                "This page came over HTTPS, but sign-in cookies may also be sent over plain HTTP. "
                "Set DJANGO_BEHIND_HTTPS_PROXY=true (or DJANGO_SSL_REDIRECT=true).",
            )
        return Check("https", "HTTPS", OK, "Pages are served over HTTPS and sign-in cookies are HTTPS-only.")
    host = request.get_host().split(":")[0] if request is not None else ""
    if settings.DEBUG or host in LOCAL_HOSTS:
        return Check(
            "https",
            "HTTPS",
            WARN,
            "This page came over plain HTTP. That's fine for a test copy on your own computer; "
            "a real site needs HTTPS.",
        )
    return Check(
        "https",
        "HTTPS",
        FAIL,
        "This page came over plain HTTP, so passwords and sign-ins travel unencrypted. Turn on HTTPS "
        "(your install guide's HTTPS step). If HTTPS is on at a proxy, set DJANGO_BEHIND_HTTPS_PROXY=true.",
    )


def hsts() -> Check:
    seconds = settings.SECURE_HSTS_SECONDS
    if not seconds:
        return Check(
            "hsts",
            "HSTS (always use HTTPS)",
            WARN,
            "Off. Once HTTPS works, set DJANGO_HSTS_SECONDS=3600, then 31536000 (a year) after a week.",
        )
    if seconds < 31536000:
        return Check(
            "hsts",
            "HSTS (always use HTTPS)",
            OK,
            f"On for {seconds} seconds. Raise it to 31536000 (a year) when ready.",
        )
    return Check("hsts", "HSTS (always use HTTPS)", OK, "On for a year or more.")


# --- The certificate -------------------------------------------------------------


def certificate_expiry(host: str, port: int = 443, timeout: float = 5.0) -> datetime:
    """When the certificate at host:port expires. Raises ssl.SSLError or OSError."""
    context = ssl.create_default_context()
    with (
        socket.create_connection((host, port), timeout=timeout) as sock,
        context.wrap_socket(sock, server_hostname=host) as tls,
    ):
        cert = tls.getpeercert()
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), tz=dt_timezone.utc)


def certificate(host: str | None = None, use_cache: bool = True) -> Check:
    title = "HTTPS certificate"
    warn_days = conf.value("CERT_WARN_DAYS")
    if warn_days <= 0:
        return Check("certificate", title, INFO, "Not checked (CERT_WARN_DAYS is 0).", alert=True)
    host = host if host is not None else mail.site_host()
    if not host or host in LOCAL_HOSTS:
        return Check(
            "certificate",
            title,
            INFO,
            "Not checked: Syllabrary doesn't know its public address. Set SYLLABRARY_SITE_URL.",
            alert=True,
        )
    cache_key = f"syllabrary-cert-{host}"
    result = cache.get(cache_key) if use_cache else None
    if result is None:
        try:
            result = ("ok", certificate_expiry(host).isoformat())
        except ssl.SSLCertVerificationError as exc:
            result = ("invalid", str(exc.verify_message or exc))
        except (OSError, ssl.SSLError, KeyError, ValueError) as exc:
            result = ("unreachable", f"{type(exc).__name__}: {exc}")
        cache.set(cache_key, result, 3600)
    kind, value = result
    if kind == "invalid":
        return Check(
            "certificate",
            title,
            FAIL,
            f"Browsers will refuse {host}: the certificate isn't valid ({value}). Renew or replace it.",
            alert=True,
        )
    if kind == "unreachable":
        return Check(
            "certificate",
            title,
            INFO,
            f"Couldn't reach {host} on port 443 from the server to check ({value[:150]}). "
            "That's normal when the server can't see its own public address.",
            alert=True,
        )
    expires = datetime.fromisoformat(value)
    days = (expires - timezone.now()).days
    when = dateformat.format(timezone.localtime(expires), "F j, Y")
    if days < 7:
        status = FAIL
    elif days < warn_days:
        status = WARN
    else:
        status = OK
    text = f"The certificate for {host} expires on {when}, in {days} days."
    if status != OK:
        text += " Renew it now. Automatic renewal (Let's Encrypt, Caddy, certbot) may have stopped working."
    return Check("certificate", title, status, text, alert=True)


# --- Sign-in, schedule, email, jobs ------------------------------------------------------


def sso() -> Check:
    if settings.SSO_ENABLED:
        extra = " Only superusers can use a password." if settings.LOCAL_LOGIN == "admins-only" else ""
        expires = settings.SSO_SECRET_EXPIRES
        if expires is not None:
            days = (expires - timezone.localdate()).days
            when = dateformat.format(expires, "N j, Y")
            if days < 0:
                text = (
                    f"The SSO client secret or certificate expired on {when}. Sign-in through your identity "
                    "provider is probably broken. Register a new one and update the settings "
                    "(sudo ./syllabrary.sh sso)."
                )
                return Check("sso", "Single sign-on", FAIL, text, alert=True)
            if days <= 30:
                text = (
                    f"On ({settings.SSO_PROTOCOL.upper()}).{extra} The SSO client secret or certificate expires "
                    f"on {when}, in {days} days. Register a new one with your identity team now, before "
                    "sign-in breaks (sudo ./syllabrary.sh sso)."
                )
                return Check("sso", "Single sign-on", WARN, text, alert=True)
            extra += f" The client secret or certificate expires {when}."
        return Check(
            "sso",
            "Single sign-on",
            OK,
            f"On ({settings.SSO_PROTOCOL.upper()}).{extra}",
            alert=True,
        )
    return Check(
        "sso",
        "Single sign-on",
        INFO,
        "Off. People sign in with Syllabrary usernames and passwords.",
    )


def schedule_sync() -> Check:
    title = "Schedule sync"
    if not sync_runs.automatic_sync_on():
        last = ScheduleSyncRun.objects.filter(kind=ScheduleSyncRun.UPLOAD).first()
        text = (
            "Not automatic: the schedule is uploaded by hand. Connect your SIS (Connections, Class schedule) "
            "so it updates every night."
        )
        if last:
            text += f" Last upload {_ago(last.started)}."
        return Check(
            "sync", title, INFO, text, reverse("syllabrary:import_schedule"), "Open Import schedule", alert=True
        )
    link, link_text = reverse("syllabrary:schedule_sync"), "Open Schedule sync"
    if not conf.value("SIS_SYNC_ENABLED"):
        return Check(
            "sync",
            title,
            INFO,
            "Paused: the nightly sync changes nothing until it is turned back on (Connections, Class schedule).",
            reverse("syllabrary:connection", args=["schedule"]),
            "Open the schedule connection",
            alert=True,
        )
    last = ScheduleSyncRun.objects.filter(kind=ScheduleSyncRun.SYNC).first()
    if last is None:
        return Check("sync", title, WARN, "No automatic sync has run yet.", link, link_text, alert=True)
    if last.status == ScheduleSyncRun.FAILED:
        return Check(
            "sync",
            title,
            FAIL,
            f"The last sync ({_ago(last.started)}) failed: {last.error[:300]}",
            link,
            link_text,
            alert=True,
        )
    if last.stopped:
        return Check(
            "sync",
            title,
            FAIL,
            f"The last sync started {_ago(last.started)} and never finished.",
            link,
            link_text,
            alert=True,
        )
    upcoming = sync_runs.next_run()
    if upcoming.late:
        return Check(
            "sync",
            title,
            WARN,
            f"No sync has run since {_ago(last.started)}, and one was expected. Check the scheduled task.",
            link,
            link_text,
            alert=True,
        )
    if last.status == ScheduleSyncRun.WARNING:
        return Check(
            "sync",
            title,
            OK,
            f"The last sync ({_ago(last.started)}) worked, with warnings.",
            link,
            link_text,
            alert=True,
        )
    return Check("sync", title, OK, f"The last sync ({_ago(last.started)}) worked.", link, link_text, alert=True)


def departments() -> Check:
    from . import departments as mapping

    title = "Departments"
    link, link_text = reverse("syllabrary:departments"), "Open Departments"
    status = mapping.status()
    if not status["departments"]:
        return Check(
            "departments", title, INFO, "No departments: the compliance dashboard groups by subject.", link, link_text
        )
    last = status["last"]
    if last is not None and status["on"] and (last.status == last.FAILED or last.stopped):
        why = last.error[:300] if last.error else "it never finished"
        return Check(
            "departments",
            title,
            WARN,
            f"The department table could not be read {_ago(last.started)}: {why}",
            link,
            link_text,
        )
    if status["unassigned"]:
        return Check(
            "departments",
            title,
            WARN,
            f"{status['unassigned']} subjects in the current schedule have no department "
            f"({status['unassigned_sections']} sections), so no chair sees them.",
            link,
            link_text,
        )
    text = f"{status['departments']} departments; every subject in the current schedule has one."
    if status["differs"]:
        text += f" {status['differs']} choices differ from the official table (on purpose, or worth a look)."
    return Check("departments", title, OK, text, link, link_text)


def email() -> Check:
    title = "Email"
    if not mail.configured():
        return Check(
            "email",
            title,
            WARN,
            "Not set up, so nobody is emailed about problems. Set EMAIL_HOST to your institution's mail relay.",
        )
    if not mail.sender_set():
        return Check(
            "email",
            title,
            WARN,
            "Set DEFAULT_FROM_EMAIL to the sender address your IT department approved; most relays refuse "
            "the placeholder.",
        )
    recipients = mail.alert_recipients()
    if not recipients:
        return Check(
            "email",
            title,
            WARN,
            "Nobody gets alerts. Set ALERT_EMAILS, or give a superuser an email address.",
        )
    relay = f"{settings.EMAIL_HOST}:{settings.EMAIL_PORT}" if settings.EMAIL_HOST else settings.EMAIL_BACKEND
    count = len(recipients)
    return Check(
        "email",
        title,
        OK,
        f"Sent through {relay} from {mail.sender()}. Alerts go to {count} "
        f"address{'es' if count != 1 else ''}. Use the button below to check it works.",
    )


def health_job() -> Check:
    title = "Health alerts job"
    beat = Heartbeat.get(Heartbeat.HEALTH_CHECK)
    if beat is None:
        return Check(
            "health-job",
            title,
            WARN,
            "manage.py check_health has never run, so nobody is told about problems. Schedule it hourly.",
        )
    if timezone.now() - beat.last > HEALTH_CHECK_LATE:
        return Check(
            "health-job",
            title,
            WARN,
            f"check_health last ran {_ago(beat.last)}. It should run every hour; check the scheduled task.",
        )
    return Check("health-job", title, OK, f"check_health last ran {_ago(beat.last)}.")


def backups() -> Check:
    title = "Backups"
    hours = conf.value("BACKUP_MAX_AGE_HOURS")
    if hours <= 0:
        return Check(
            "backups",
            title,
            INFO,
            "Not checked by Syllabrary (BACKUP_MAX_AGE_HOURS is 0). Make sure your database team or "
            "platform backs up the database.",
            alert=True,
        )
    beat = Heartbeat.get(Heartbeat.BACKUP)
    if beat is None:
        return Check(
            "backups",
            title,
            WARN,
            "Syllabrary hasn't heard about a backup. Schedule nightly backups; if another tool makes them, "
            "have it run manage.py record_backup afterwards, or set BACKUP_MAX_AGE_HOURS=0.",
            alert=False,
        )
    if not beat.ok:
        return Check("backups", title, FAIL, f"The last backup ({_ago(beat.last)}) failed: {beat.detail}", alert=True)
    if timezone.now() - beat.last > timedelta(hours=hours):
        return Check(
            "backups",
            title,
            FAIL,
            f"The last backup was {_ago(beat.last)}; one is expected every {hours} hours. Check the scheduled backup.",
            alert=True,
        )
    detail = f" ({beat.detail})" if beat.detail else ""
    return Check("backups", title, OK, f"The last backup was {_ago(beat.last)}{detail}.", alert=True)


def offsite_backups() -> Check:
    title = "Offsite backup copies"
    dest = settings.BACKUP_OFFSITE_DEST
    beat = Heartbeat.get(Heartbeat.BACKUP_OFFSITE)
    if not dest and beat is None:
        return Check(
            "offsite",
            title,
            INFO,
            "Backups stay on this server, so losing the server loses them too. Set BACKUP_OFFSITE_DEST "
            "to a mounted folder or rclone remote and each backup is copied there as it is made.",
        )
    if beat is None:
        return Check(
            "offsite",
            title,
            WARN,
            "BACKUP_OFFSITE_DEST is set, but no offsite copy has been made yet. The next backup makes one.",
            alert=True,
        )
    if not beat.ok:
        return Check(
            "offsite",
            title,
            FAIL,
            f"Copying the last backup offsite ({_ago(beat.last)}) failed: {beat.detail}",
            alert=True,
        )
    hours = conf.value("BACKUP_MAX_AGE_HOURS")
    if hours > 0 and timezone.now() - beat.last > timedelta(hours=hours):
        return Check(
            "offsite",
            title,
            FAIL,
            f"The last offsite copy was {_ago(beat.last)}; one is made with every backup. Check the "
            "scheduled backup and the offsite destination.",
            alert=True,
        )
    detail = f" ({beat.detail})" if beat.detail else ""
    return Check("offsite", title, OK, f"The last backup was copied offsite {_ago(beat.last)}{detail}.", alert=True)


# The restore test runs monthly; past this, someone turned it off or it is stuck.
RESTORE_TEST_LATE = timedelta(days=40)


def restore_test() -> Check:
    title = "Backup restore test"
    beat = Heartbeat.get(Heartbeat.BACKUP_VERIFIED)
    if beat is None:
        return Check(
            "restore-test",
            title,
            WARN,
            "No backup has been restore-tested yet, so nobody knows the backups actually work. "
            "sudo ./syllabrary.sh schedule-jobs sets up a monthly test (verify-backup).",
        )
    if not beat.ok:
        return Check(
            "restore-test",
            title,
            FAIL,
            f"The last restore test ({_ago(beat.last)}) failed: {beat.detail} Until this is fixed, "
            "assume the backups cannot be restored.",
            alert=True,
        )
    if timezone.now() - beat.last > RESTORE_TEST_LATE:
        return Check(
            "restore-test",
            title,
            WARN,
            f"The last restore test was {_ago(beat.last)}. It should run monthly; check the scheduled task.",
            alert=True,
        )
    detail = f" ({beat.detail})" if beat.detail else ""
    return Check("restore-test", title, OK, f"A backup was restored and checked {_ago(beat.last)}{detail}.", alert=True)


def audit_chain() -> Check:
    title = "Audit trail"
    link = reverse("admin:syllabrary_auditevent_changelist")
    beat = Heartbeat.get(Heartbeat.AUDIT_VERIFIED)
    if beat is None:
        return Check(
            "audit",
            title,
            WARN,
            "Not verified yet. check_health verifies it once a day, or run manage.py verify_audit_log.",
            link,
            "Open audit events",
            alert=True,
        )
    if not beat.ok:
        return Check(
            "audit",
            title,
            FAIL,
            f"Verification {_ago(beat.last)} found changes made directly in the database: {beat.detail}. "
            "Tell your security office.",
            link,
            "Open audit events",
            alert=True,
        )
    if timezone.now() - beat.last > AUDIT_VERIFY_LATE:
        return Check(
            "audit",
            title,
            WARN,
            f"Last verified {_ago(beat.last)}. Is check_health running?",
            link,
            "Open audit events",
            alert=True,
        )
    return Check(
        "audit", title, OK, f"Verified {_ago(beat.last)}: {beat.detail}.", link, "Open audit events", alert=True
    )


def time_zone() -> Check:
    now = dateformat.format(timezone.localtime(), r"g:i A \o\n F j")
    if not os.environ.get("TIME_ZONE"):
        return Check(
            "time-zone",
            "Time zone",
            WARN,
            f"Not set, so Syllabrary uses {settings.TIME_ZONE}; it thinks it is {now}. Set TIME_ZONE to your "
            "institution's time zone (for example America/Chicago or Europe/London).",
        )
    return Check("time-zone", "Time zone", OK, f"{settings.TIME_ZONE}. Syllabrary thinks it is {now}.")


def migrations() -> Check:
    try:
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    except Exception as exc:  # the database isn't reachable
        return Check("migrations", "Database is up to date", FAIL, f"Couldn't read the database: {exc}", alert=True)
    if pending:
        return Check(
            "migrations",
            "Database is up to date",
            FAIL,
            f"{len(pending)} database update(s) haven't been applied, so some pages may fail. "
            "Run manage.py migrate (Docker installs do this when they start).",
            alert=True,
        )
    return Check("migrations", "Database is up to date", OK, "Every database update is applied.", alert=True)


def database() -> Check:
    vendor = connection.vendor
    names = {"postgresql": "PostgreSQL", "microsoft": "SQL Server", "mysql": "MySQL or MariaDB", "sqlite": "SQLite"}
    name = names.get(vendor, vendor)
    if vendor == "sqlite":
        return Check(
            "database",
            "Database",
            WARN,
            "SQLite, a single file. Fine for a trial or a test copy; use PostgreSQL, SQL Server or MySQL "
            "for the real site.",
        )
    return Check("database", "Database", OK, f"{name}.")


def shared_text() -> Check:
    pending = SiteSettings.load().shared_text_pending
    if pending:
        return Check(
            "shared-text",
            "Shared text on published syllabi",
            WARN,
            f"Shared or template text changed {_ago(pending)} on more syllabi than could be updated at once. "
            "Run manage.py republish_shared_text.",
        )
    return Check(
        "shared-text", "Shared text on published syllabi", OK, "Every published syllabus has the current text."
    )


def version() -> Check:
    title = "Version and environment"
    what = f"Syllabrary {release.describe()}"
    env = release.environment()
    if env == "production":
        return Check("version", title, OK, f"{what}, running as the production site.")
    return Check(
        "version",
        title,
        OK,
        f"{what}, running as a {env} copy: every page shows a banner saying so, search engines are asked not "
        f"to list it, and emails are marked {env.upper()}. Set SYLLABRARY_ENVIRONMENT=production on the real site.",
    )


def updates_check() -> Check:
    """What the weekly update job last found and did (syllabrary.sh update --auto)."""
    title = "Updates"
    found = updates.last()
    if found is None:
        return Check(
            "updates",
            title,
            INFO,
            f"Syllabrary {release.version()}. No update job has reported in. On Linux with Docker, "
            "sudo ./syllabrary.sh schedule-jobs turns on weekly automatic updates; other installs are updated "
            "by hand each term (see the install guide).",
        )
    report, beat = found
    when = _ago(beat.last)
    mode = updates.MODES.get(report.mode, report.mode or "not set")
    newest = f" Newest release: {report.newest}." if report.newest else ""
    if report.result == "failed":
        # On purpose, this alerts on top of the job's own report email: an update
        # that failed outright stays a problem, so check_health keeps raising it
        # (daily while it lasts) until someone fixes or rolls it back.
        return Check("updates", title, FAIL, f"{when}: {report.sentence()}{newest}", alert=True)
    if report.result == "rolled-back":
        # The site is fine (it was put back) and the update report already went out.
        return Check(
            "updates",
            title,
            WARN,
            f"{when}: {report.sentence()} Please report it (SUPPORT.md); the next run tries again.{newest}",
        )
    if report.result == "held":
        return Check("updates", title, WARN, f"Last run {when}. {report.sentence()}{newest}")
    if report.mode and report.mode != "off" and timezone.now() - beat.last > UPDATE_JOB_LATE:
        return Check(
            "updates",
            title,
            WARN,
            f"The weekly update job last reported {when}; it should run every Sunday. Check the scheduled "
            f"jobs (sudo ./syllabrary.sh schedule-jobs).{newest}",
        )
    if report.newest and report.current and report.newest != report.current and report.mode in ("off", "security"):
        return Check(
            "updates",
            title,
            WARN,
            f"Running {report.current}; {report.newest} is available. Automatic updates: {mode}. "
            f"Install it with sudo ./syllabrary.sh update (it backs up first and undoes itself if it fails).",
        )
    return Check("updates", title, OK, f"Last run {when}: {report.sentence()} Automatic updates: {mode}.{newest}")


# --- Putting them together -----------------------------------------------------


def run_all(request=None, check_certificate: bool = True) -> list[Check]:
    """Every check, in the order the Site check page shows them."""
    checks = [
        version(),
        debug(),
        secret_key(),
        allowed_hosts(),
        https(request),
        hsts(),
    ]
    if check_certificate:
        host = mail.site_host()
        if not host and request is not None:
            host = request.get_host().split(":")[0]
        checks.append(certificate(host))
    checks += [
        updates_check(),
        sso(),
        schedule_sync(),
        departments(),
        email(),
        health_job(),
        backups(),
        offsite_backups(),
        restore_test(),
        audit_chain(),
        time_zone(),
        migrations(),
        database(),
        shared_text(),
    ]
    return checks


def alert_checks() -> list[Check]:
    """What check_health emails about: the jobs and things that break without anyone touching them."""
    return [
        schedule_sync(),
        backups(),
        offsite_backups(),
        restore_test(),
        sso(),
        certificate(use_cache=False),
        audit_chain(),
        migrations(),
        updates_check(),
    ]


def summary(checks: list[Check]) -> dict:
    counts = {s: sum(1 for c in checks if c.status == s) for s in (OK, WARN, FAIL, INFO)}
    return {"checks": checks, "counts": counts, "worst": FAIL if counts[FAIL] else WARN if counts[WARN] else OK}


HEADLINE_CACHE_KEY = "sitecheck:headline"


def headline(request=None) -> dict:
    """A one-line health summary for the admin home page, cached for five minutes.

    Leaves out the HTTPS certificate check (it opens a network connection); the
    Site check page itself runs every check."""
    found = cache.get(HEADLINE_CACHE_KEY)
    if found is None:
        try:
            found = summary(run_all(request, check_certificate=False))
            found = {"counts": found["counts"], "worst": found["worst"]}
        except Exception:  # never let the summary break the admin home page
            log.exception("site check summary failed")
            found = {"counts": {}, "worst": WARN}
        cache.set(HEADLINE_CACHE_KEY, found, 300)
    return found
