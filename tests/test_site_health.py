"""Health alerts (check_health), the Site check page, outgoing email, and the Start a new term checklist."""

import csv
import io
import ssl
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.core import mail as outbox
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary import alerts, mail, new_term, sitecheck
from syllabrary.models import (
    AuditEvent,
    HealthAlert,
    Heartbeat,
    Instructor,
    ScheduleSyncRun,
    Section,
    SharedSection,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
    Term,
    TermChecklistItem,
)
from syllabrary.sync import sync
from tests.test_sis import SAMPLE

LOCMEM = "django.core.mail.backends.locmem.EmailBackend"
SMTP = "django.core.mail.backends.smtp.EmailBackend"
SPRING = "202702"


@pytest.fixture
def email_on(settings):
    settings.EMAIL_BACKEND = LOCMEM
    settings.EMAIL_HOST = "smtp-relay.example.edu"
    settings.DEFAULT_FROM_EMAIL = "Syllabus <noreply@example.edu>"
    settings.ALERT_EMAILS = ["it@example.edu"]
    settings.SITE_URL = "https://syllabus.example.edu"
    return settings


@pytest.fixture
def staff(db):
    return get_user_model().objects.create_user(
        "staff", email="staff@example.edu", password="x-test-pass-123", is_staff=True
    )


@pytest.fixture
def staff_client(client, staff):
    client.force_login(staff)
    return client


def statuses(checks):
    return {c.key: c.status for c in checks}


# --- Outgoing email ---------------------------------------------------------------


def test_email_is_off_without_a_relay(settings):
    settings.EMAIL_BACKEND = SMTP
    settings.EMAIL_HOST = ""
    assert not mail.configured()
    assert not mail.send(["a@example.edu"], "Hi", "Body")
    settings.EMAIL_HOST = "relay"
    assert mail.configured()
    settings.EMAIL_BACKEND = LOCMEM
    settings.EMAIL_HOST = ""
    assert mail.configured()


def test_send_adds_prefix_and_never_raises(email_on, monkeypatch):
    assert mail.send(["a@example.edu"], "Hi", "Body", html="<p>Body</p>", reply_to=["r@example.edu"])
    sent = outbox.outbox[-1]
    assert sent.subject == "[Syllabrary] Hi" and sent.from_email == "Syllabus <noreply@example.edu>"
    assert sent.reply_to == ["r@example.edu"] and sent.alternatives
    assert not mail.send([], "Hi", "Body")

    def broken(self, *a, **k):
        raise OSError("connection refused")

    monkeypatch.setattr("django.core.mail.EmailMultiAlternatives.send", broken)
    assert not mail.send(["a@example.edu"], "Hi", "Body")


@pytest.mark.django_db
def test_alert_recipients_fall_back_to_superusers(settings):
    settings.ALERT_EMAILS = []
    User = get_user_model()
    User.objects.create_superuser("root", email="root@example.edu", password="x")
    User.objects.create_superuser("noemail", email="", password="x")
    User.objects.create_superuser("gone", email="gone@example.edu", password="x", is_active=False)
    assert mail.alert_recipients() == ["root@example.edu"]
    settings.ALERT_EMAILS = ["a@example.edu", "a@example.edu", "b@example.edu"]
    assert mail.alert_recipients() == ["a@example.edu", "b@example.edu"]


def test_site_url_sources(settings, rf):
    settings.SITE_URL = ""
    settings.ALLOWED_HOSTS = ["localhost", ".example.edu"]
    assert mail.site_url() == "https://example.edu"
    assert mail.site_host() == "example.edu"
    request = rf.get("/", HTTP_HOST="localhost")
    assert mail.site_url(request) == "http://localhost"
    settings.ALLOWED_HOSTS = ["localhost", "*"]
    assert mail.site_url() == ""
    settings.SITE_URL = "https://syllabus.example.edu"
    assert mail.site_url(request) == "https://syllabus.example.edu"


def test_sender_placeholder_is_noticed(settings):
    settings.DEFAULT_FROM_EMAIL = "syllabrary@localhost"
    assert not mail.sender_set()
    settings.DEFAULT_FROM_EMAIL = "noreply@example.edu"
    assert mail.sender_set()


# --- Individual checks -------------------------------------------------------------


def test_settings_checks(settings, rf):
    settings.DEBUG = True
    settings.SECRET_KEY = "insecure-dev-key-do-not-use-in-production"
    assert sitecheck.debug().status == "fail"
    assert sitecheck.secret_key().status == "fail"
    settings.DEBUG = False
    settings.SECRET_KEY = "k" * 50
    assert sitecheck.debug().status == "ok"
    check = sitecheck.secret_key()
    assert check.status == "ok" and "k" * 10 not in check.summary  # never shown

    settings.ALLOWED_HOSTS = ["*"]
    assert sitecheck.allowed_hosts().status == "fail"
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    assert sitecheck.allowed_hosts().status == "warn"
    settings.ALLOWED_HOSTS = ["syllabus.example.edu"]
    assert sitecheck.allowed_hosts().status == "ok"

    settings.SECURE_HSTS_SECONDS = 0
    assert sitecheck.hsts().status == "warn"
    settings.SECURE_HSTS_SECONDS = 3600
    assert sitecheck.hsts().status == "ok" and "Raise" in sitecheck.hsts().summary
    settings.SECURE_HSTS_SECONDS = 31536000
    assert sitecheck.hsts().summary == "On for a year or more."


def test_https_check(settings, rf):
    settings.DEBUG = False
    settings.ALLOWED_HOSTS = ["syllabus.example.edu", "localhost"]
    settings.SESSION_COOKIE_SECURE = True
    assert sitecheck.https(rf.get("/", secure=True, HTTP_HOST="syllabus.example.edu")).status == "ok"
    settings.SESSION_COOKIE_SECURE = False
    assert sitecheck.https(rf.get("/", secure=True, HTTP_HOST="syllabus.example.edu")).status == "warn"
    assert sitecheck.https(rf.get("/", HTTP_HOST="syllabus.example.edu")).status == "fail"
    assert sitecheck.https(rf.get("/", HTTP_HOST="localhost")).status == "warn"
    assert sitecheck.https(None).status == "fail"


def test_certificate_check(settings, monkeypatch):
    settings.CERT_WARN_DAYS = 21
    days = {"n": 90}

    def expiry(host, port=443, timeout=5.0):
        return timezone.now() + timedelta(days=days["n"], hours=1)

    monkeypatch.setattr(sitecheck, "certificate_expiry", expiry)
    assert sitecheck.certificate("syllabus.example.edu", use_cache=False).status == "ok"
    days["n"] = 10
    check = sitecheck.certificate("syllabus.example.edu", use_cache=False)
    assert check.status == "warn" and "in 10 days" in check.summary and check.alert
    days["n"] = 3
    assert sitecheck.certificate("syllabus.example.edu", use_cache=False).status == "fail"

    def invalid(host, port=443, timeout=5.0):
        error = ssl.SSLCertVerificationError("bad")
        error.verify_message = "certificate has expired"
        raise error

    monkeypatch.setattr(sitecheck, "certificate_expiry", invalid)
    check = sitecheck.certificate("syllabus.example.edu", use_cache=False)
    assert check.status == "fail" and "certificate has expired" in check.summary

    def unreachable(host, port=443, timeout=5.0):
        raise OSError("timed out")

    monkeypatch.setattr(sitecheck, "certificate_expiry", unreachable)
    assert sitecheck.certificate("syllabus.example.edu", use_cache=False).status == "info"
    assert sitecheck.certificate("localhost").status == "info"
    settings.SITE_URL = ""
    settings.ALLOWED_HOSTS = ["localhost"]
    assert sitecheck.certificate().status == "info"
    settings.CERT_WARN_DAYS = 0
    assert "CERT_WARN_DAYS" in sitecheck.certificate("syllabus.example.edu").summary


def test_certificate_expiry_reads_the_peer_certificate(monkeypatch):
    class FakeTLS:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def getpeercert(self):
            return {"notAfter": "Jan  1 00:00:00 2030 GMT"}

    class FakeContext:
        def wrap_socket(self, sock, server_hostname):
            assert server_hostname == "syllabus.example.edu"
            return FakeTLS()

    monkeypatch.setattr(sitecheck.socket, "create_connection", lambda addr, timeout: FakeTLS())
    monkeypatch.setattr(sitecheck.ssl, "create_default_context", FakeContext)
    assert sitecheck.certificate_expiry("syllabus.example.edu").year == 2030


def test_sso_check(settings):
    settings.SSO_ENABLED = False
    assert sitecheck.sso().status == "info"
    settings.SSO_ENABLED, settings.SSO_PROTOCOL, settings.LOCAL_LOGIN = True, "saml", "admins-only"
    check = sitecheck.sso()
    assert check.status == "ok" and "SAML" in check.summary and "superusers" in check.summary


@pytest.mark.django_db
def test_sso_secret_expiry(settings):
    # alert_checks (what check_health emails about) now watches sso too.
    assert any(c.key == "sso" for c in sitecheck.alert_checks())
    """The Site check warns before the SSO client secret expires, instead of sign-in breaking by surprise."""
    settings.SSO_ENABLED, settings.SSO_PROTOCOL, settings.LOCAL_LOGIN = True, "oidc", "everyone"
    settings.SSO_SECRET_EXPIRES = timezone.localdate() + timedelta(days=365)
    check = sitecheck.sso()
    assert check.status == "ok" and "expires" in check.summary
    settings.SSO_SECRET_EXPIRES = timezone.localdate() + timedelta(days=20)
    check = sitecheck.sso()
    assert check.status == "warn" and check.alert and "20 days" in check.summary
    settings.SSO_SECRET_EXPIRES = timezone.localdate() - timedelta(days=1)
    check = sitecheck.sso()
    assert check.status == "fail" and check.alert and "expired" in check.summary


@pytest.mark.django_db
def test_offsite_backup_check(settings):
    settings.BACKUP_OFFSITE_DEST = ""
    assert sitecheck.offsite_backups().status == "info"
    settings.BACKUP_OFFSITE_DEST = "/mnt/backups"
    assert sitecheck.offsite_backups().status == "warn"  # set up, none made yet
    Heartbeat.beat(Heartbeat.BACKUP_OFFSITE, detail="to /mnt/backups")
    check = sitecheck.offsite_backups()
    assert check.status == "ok" and "/mnt/backups" in check.summary
    Heartbeat.objects.filter(key="backup_offsite").update(last=timezone.now() - timedelta(hours=30))
    assert sitecheck.offsite_backups().status == "fail"
    Heartbeat.beat(Heartbeat.BACKUP_OFFSITE, ok=False, detail="share not mounted")
    check = sitecheck.offsite_backups()
    assert check.status == "fail" and "share not mounted" in check.summary
    # A copy that keeps arriving even though the setting was cleared still shows.
    settings.BACKUP_OFFSITE_DEST = ""
    Heartbeat.beat(Heartbeat.BACKUP_OFFSITE, detail="to /mnt/backups")
    assert sitecheck.offsite_backups().status == "ok"


@pytest.mark.django_db
def test_restore_test_check():
    check = sitecheck.restore_test()
    assert check.status == "warn" and not check.alert  # never ran: shown, not emailed
    Heartbeat.beat(Heartbeat.BACKUP_VERIFIED, detail="syllabrary-2026.tar.gz: 60 tables restored")
    check = sitecheck.restore_test()
    assert check.status == "ok" and "60 tables" in check.summary
    Heartbeat.objects.filter(key="backup_verified").update(last=timezone.now() - timedelta(days=41))
    assert sitecheck.restore_test().status == "warn"
    Heartbeat.beat(Heartbeat.BACKUP_VERIFIED, ok=False, detail="loading the backup failed")
    check = sitecheck.restore_test()
    assert check.status == "fail" and check.alert and "cannot be restored" in check.summary


@pytest.mark.django_db
def test_record_backup_offsite_and_verified():
    call_command("record_backup", "--offsite", "--note", "to offsite:syllabrary")
    beat = Heartbeat.get(Heartbeat.BACKUP_OFFSITE)
    assert beat.ok and beat.detail == "to offsite:syllabrary"
    call_command("record_backup", "--verified", "--failed", "--note", "scratch database never became ready")
    beat = Heartbeat.get(Heartbeat.BACKUP_VERIFIED)
    assert not beat.ok
    with pytest.raises(CommandError):
        call_command("record_backup", "--offsite", "--verified")


@pytest.mark.django_db
def test_sync_check(settings):
    settings.SIS_ADAPTER = "csv"
    settings.SIS_SYNC_TIME = ""
    assert sitecheck.schedule_sync().status == "info"
    ScheduleSyncRun.objects.create(kind=ScheduleSyncRun.UPLOAD, status=ScheduleSyncRun.OK)
    assert "Last upload" in sitecheck.schedule_sync().summary

    settings.SIS_ADAPTER = "banner_ssb"
    assert sitecheck.schedule_sync().status == "warn"  # never ran
    run = ScheduleSyncRun.objects.create(kind=ScheduleSyncRun.SYNC, status=ScheduleSyncRun.FAILED, error="Banner down")
    check = sitecheck.schedule_sync()
    assert check.status == "fail" and "Banner down" in check.summary and check.link.endswith("/manage/sync/")
    run.status, run.started = ScheduleSyncRun.RUNNING, timezone.now() - timedelta(hours=13)
    run.save()
    assert "never finished" in sitecheck.schedule_sync().summary
    run.status, run.started = ScheduleSyncRun.WARNING, timezone.now() - timedelta(hours=1)
    run.save()
    assert sitecheck.schedule_sync().status == "ok"
    run.status = ScheduleSyncRun.OK
    run.save()
    assert sitecheck.schedule_sync().summary.endswith("worked.")
    run.started = timezone.now() - timedelta(days=3)
    run.save()
    settings.SIS_SYNC_TIME = "02:15"
    assert sitecheck.schedule_sync().status == "warn"


@pytest.mark.django_db
def test_email_check(settings, email_on):
    assert sitecheck.email().status == "ok"
    settings.ALERT_EMAILS = []
    assert "Nobody" in sitecheck.email().summary
    settings.DEFAULT_FROM_EMAIL = "syllabrary@localhost"
    assert "DEFAULT_FROM_EMAIL" in sitecheck.email().summary
    settings.EMAIL_BACKEND, settings.EMAIL_HOST = SMTP, ""
    assert sitecheck.email().status == "warn"


@pytest.mark.django_db
def test_job_checks(settings):
    assert sitecheck.health_job().status == "warn"
    Heartbeat.beat(Heartbeat.HEALTH_CHECK)
    assert sitecheck.health_job().status == "ok"
    Heartbeat.objects.filter(key="health_check").update(last=timezone.now() - timedelta(hours=5))
    assert sitecheck.health_job().status == "warn"

    settings.BACKUP_MAX_AGE_HOURS = 26
    check = sitecheck.backups()
    assert check.status == "warn" and not check.alert  # never heard of one: not emailed
    Heartbeat.beat(Heartbeat.BACKUP, detail="syllabrary-2026.tar.gz")
    assert sitecheck.backups().status == "ok" and "syllabrary-2026" in sitecheck.backups().summary
    Heartbeat.objects.filter(key="backup").update(last=timezone.now() - timedelta(hours=30))
    assert sitecheck.backups().status == "fail"
    Heartbeat.beat(Heartbeat.BACKUP, ok=False, detail="disk full")
    assert "disk full" in sitecheck.backups().summary
    settings.BACKUP_MAX_AGE_HOURS = 0
    assert sitecheck.backups().status == "info"

    assert sitecheck.audit_chain().status == "warn"
    Heartbeat.beat(Heartbeat.AUDIT_VERIFIED, detail="3 events, chain intact")
    assert sitecheck.audit_chain().status == "ok"
    Heartbeat.objects.filter(key="audit_verified").update(last=timezone.now() - timedelta(days=4))
    assert sitecheck.audit_chain().status == "warn"
    Heartbeat.beat(Heartbeat.AUDIT_VERIFIED, ok=False, detail="event 3 was changed")
    assert sitecheck.audit_chain().status == "fail"


@pytest.mark.django_db
def test_other_checks(settings, monkeypatch):
    monkeypatch.delenv("TIME_ZONE", raising=False)
    assert sitecheck.time_zone().status == "warn"
    monkeypatch.setenv("TIME_ZONE", "America/Chicago")
    assert sitecheck.time_zone().status == "ok"
    assert sitecheck.migrations().status == "ok"
    real_connection = sitecheck.connection
    monkeypatch.setattr(sitecheck, "connection", SimpleNamespace(vendor="sqlite"))
    assert sitecheck.database().status == "warn"
    monkeypatch.setattr(sitecheck, "connection", SimpleNamespace(vendor="postgresql"))
    assert sitecheck.database().summary == "PostgreSQL."
    monkeypatch.setattr(sitecheck, "connection", real_connection)

    class Pending:
        def __init__(self, conn):
            self.loader = type("L", (), {"graph": type("G", (), {"leaf_nodes": lambda self: []})()})()

        def migration_plan(self, targets):
            return [("syllabrary", "9999")]

    monkeypatch.setattr(sitecheck, "MigrationExecutor", Pending)
    assert sitecheck.migrations().status == "fail"

    def broken(conn):
        raise RuntimeError("no database")

    monkeypatch.setattr(sitecheck, "MigrationExecutor", broken)
    assert "no database" in sitecheck.migrations().summary

    assert sitecheck.shared_text().status == "ok"
    SiteSettings.objects.filter(pk=SiteSettings.load().pk).update(shared_text_pending=timezone.now())
    assert sitecheck.shared_text().status == "warn"


# --- Alerts ------------------------------------------------------------------------


def problem(key="backups", title="Backups", status="fail"):
    return sitecheck.Check(key, title, status, f"{title} is broken.", alert=True)


@pytest.mark.django_db
def test_each_problem_is_emailed_once_then_again_then_when_fixed(email_on):
    start = timezone.now()
    first = alerts.process([problem()], now=start)
    assert first.sent and [c.key for c in first.new] == ["backups"]
    message = outbox.outbox[-1]
    assert message.to == ["it@example.edu"]
    assert "Backups" in message.subject and "NEW: Backups" in message.body
    assert "site-health/#check-backups" in message.body
    assert "https://syllabus.example.edu/manage/site-check/" in message.body
    assert AuditEvent.objects.filter(event="health.alert_sent").exists()

    again = alerts.process([problem()], now=start + timedelta(hours=1))
    assert not again.to_send and len(outbox.outbox) == 1

    later = alerts.process([problem(), problem("audit", "Audit trail")], now=start + timedelta(hours=25))
    assert [c.key for c in later.repeated] == ["backups"] and [c.key for c in later.new] == ["audit"]
    assert "STILL A PROBLEM: Backups" in outbox.outbox[-1].body

    fixed = alerts.process([problem("audit", "Audit trail")], now=start + timedelta(hours=26))
    assert [a.key for a in fixed.fixed] == ["backups"]
    assert "Fixed since the last alert" in outbox.outbox[-1].body
    assert not HealthAlert.objects.get(key="backups").active

    done = alerts.process([], now=start + timedelta(hours=27))
    assert outbox.outbox[-1].subject == "[Syllabrary] Fixed: Audit trail" and done.sent


@pytest.mark.django_db
def test_unsent_alerts_are_tried_again_and_quiet_fixes_say_nothing(settings):
    settings.EMAIL_BACKEND, settings.EMAIL_HOST = SMTP, ""
    first = alerts.process([problem()])
    assert first.to_send and not first.sent
    assert HealthAlert.objects.get(key="backups").last_sent is None
    second = alerts.process([problem()])
    assert [c.key for c in second.repeated] == ["backups"]  # still never told anyone
    fixed = alerts.process([])
    assert not fixed.fixed  # nobody heard about it, so no "fixed" email


@pytest.mark.django_db
def test_check_health_command(email_on, settings, monkeypatch):
    settings.CERT_WARN_DAYS = 0
    settings.BACKUP_MAX_AGE_HOURS = 26
    Heartbeat.beat(Heartbeat.BACKUP)
    Heartbeat.objects.filter(key="backup").update(last=timezone.now() - timedelta(hours=40))
    out = io.StringIO()
    call_command("check_health", stdout=out)
    text = out.getvalue()
    assert "PROBLEM: Backups" in text and "Emailed 1 address(es)." in text
    assert Heartbeat.get("health_check") is not None
    assert Heartbeat.get("audit_verified").ok

    Heartbeat.beat(Heartbeat.BACKUP)
    out = io.StringIO()
    call_command("check_health", stdout=out)
    assert "FIXED: Backups" in out.getvalue() and "OK: no problems found." in out.getvalue()

    out = io.StringIO()
    call_command("check_health", "--no-email", stdout=out)
    assert "Emailed" not in out.getvalue()
    # Hourly runs are not in the audit trail as command runs.
    assert not AuditEvent.objects.filter(event="command.run", details__command="check_health").exists()


@pytest.mark.django_db
def test_check_health_says_when_email_is_off(settings):
    settings.EMAIL_BACKEND, settings.EMAIL_HOST = SMTP, ""
    settings.CERT_WARN_DAYS = 0
    Heartbeat.beat(Heartbeat.BACKUP, ok=False, detail="disk full")
    out = io.StringIO()
    call_command("check_health", stdout=out)
    assert "Nothing was emailed: email isn't set up" in out.getvalue()


@pytest.mark.django_db
def test_a_tampered_audit_trail_is_alerted(email_on, settings):
    settings.CERT_WARN_DAYS = 0
    from syllabrary import audit

    audit.record("test.one")
    audit.record("test.two")
    AuditEvent.objects.filter(event="test.one").update(details={"changed": "yes"})
    call_command("check_health", "--verify-audit", stdout=io.StringIO())
    assert not Heartbeat.get("audit_verified").ok
    assert "Audit trail" in outbox.outbox[-1].body
    with pytest.raises(CommandError):
        call_command("verify_audit_log", stdout=io.StringIO(), stderr=io.StringIO())


@pytest.mark.django_db
def test_record_backup_and_send_test_email(email_on, settings):
    call_command("record_backup", "--note", "nightly", stdout=io.StringIO())
    assert Heartbeat.get("backup").ok and Heartbeat.get("backup").detail == "nightly"
    call_command("record_backup", "--failed", stdout=io.StringIO())
    assert not Heartbeat.get("backup").ok

    out = io.StringIO()
    call_command("send_test_email", "me@example.edu", stdout=out)
    assert outbox.outbox[-1].to == ["me@example.edu"] and "test email" in outbox.outbox[-1].body
    call_command("send_test_email", stdout=io.StringIO())
    assert outbox.outbox[-1].to == ["it@example.edu"]

    settings.ALERT_EMAILS = []
    with pytest.raises(CommandError, match="Say who"):
        call_command("send_test_email", stdout=io.StringIO())
    settings.EMAIL_BACKEND, settings.EMAIL_HOST = SMTP, ""
    with pytest.raises(CommandError, match="isn't set up"):
        call_command("send_test_email", "me@example.edu", stdout=io.StringIO())
    settings.EMAIL_BACKEND = "tests.test_site_health.RefusingBackend"
    with pytest.raises(CommandError, match="didn't accept"):
        call_command("send_test_email", "me@example.edu", stdout=io.StringIO())


class RefusingBackend:
    def __init__(self, *a, **k):
        pass

    def send_messages(self, messages):
        raise OSError("relay refused")


# --- The Site check page --------------------------------------------------------------


def test_site_check_is_for_staff(client, db):
    resp = client.get(reverse("syllabrary:site_check"))
    assert resp.status_code == 302 and "/login/" in resp.url


def test_site_check_page(staff_client, settings, email_on):
    settings.CERT_WARN_DAYS = 0
    HealthAlert.objects.create(key="backups", title="Backups")
    page = staff_client.get(reverse("syllabrary:site_check")).content.decode()
    for key in (
        "debug",
        "secret-key",
        "allowed-hosts",
        "https",
        "hsts",
        "certificate",
        "sso",
        "sync",
        "email",
        "health-job",
        "backups",
        "audit",
        "time-zone",
        "migrations",
        "database",
        "shared-text",
    ):
        assert f'id="check-{key}"' in page
        assert f"site-health/#check-{key}" in page
    assert "Health alerts sent about:</strong> Backups" in page
    assert "Send a test email to staff@example.edu" in page
    assert 'aria-current="page">Site check</a>' in page


def test_test_email_button(staff_client, staff, email_on, settings):
    url = reverse("syllabrary:send_test_email")
    assert staff_client.get(url).status_code == 405
    resp = staff_client.post(url, follow=True)
    assert outbox.outbox[-1].to == ["staff@example.edu"]
    assert "Sent a test email" in resp.content.decode()
    assert AuditEvent.objects.filter(event="email.test_sent").exists()

    settings.EMAIL_BACKEND = "tests.test_site_health.RefusingBackend"
    assert "didn" in staff_client.post(url, follow=True).content.decode()
    settings.EMAIL_BACKEND, settings.EMAIL_HOST = SMTP, ""
    assert "isn" in staff_client.post(url, follow=True).content.decode()
    staff.email = ""
    staff.save()
    assert "has no email address" in staff_client.post(url, follow=True).content.decode()


def test_run_all_uses_the_request_host_for_the_certificate(settings, monkeypatch, db):
    settings.SITE_URL = ""
    settings.ALLOWED_HOSTS = ["localhost", "testserver"]
    seen = []
    monkeypatch.setattr(sitecheck, "certificate", lambda host: seen.append(host) or problem("certificate", "Cert"))
    request = RequestFactory().get("/", HTTP_HOST="testserver")
    report = sitecheck.summary(sitecheck.run_all(request))
    assert seen == ["testserver"] and report["worst"] == "fail"


# --- Start a new term -------------------------------------------------------------------


@pytest.fixture
def term_data(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    return Term.objects.get(code=SPRING)


def test_new_term_page_without_terms(staff_client):
    page = staff_client.get(reverse("syllabrary:new_term")).content.decode()
    assert "There are no terms yet" in page


def test_new_term_checklist(staff_client, term_data, settings):
    settings.SIS_SYNC_TERMS = ["999999"]
    settings.SSO_ENABLED = False
    url = reverse("syllabrary:new_term")
    page = staff_client.get(url, {"term": SPRING}).content.decode()
    for key in ("health", "schedule", "dates", "template", "shared-text", "logins", "remind", "progress"):
        assert f'id="step-{key}"' in page
    assert "SIS_SYNC_TERMS lists 999999" in page
    assert "sections loaded" in page
    assert "have no login" in page and "has_login=no" in page
    assert "Your " in page and "syllabi are open" in page  # the message to copy
    assert 'data-copy="reminder-text"' in page

    mark = reverse("syllabrary:new_term_mark", args=[SPRING])
    resp = staff_client.post(mark, {"step": "template"})
    assert resp.status_code == 302 and resp.url.endswith("#step-template")
    item = TermChecklistItem.objects.get(term=term_data, key="template")
    assert item.done_by == "staff"
    assert AuditEvent.objects.filter(event="term.step_marked").exists()
    page = staff_client.get(url, {"term": SPRING}).content.decode()
    assert "Marked done by staff" in page
    staff_client.post(mark, {"step": "template", "action": "undo"})
    assert not TermChecklistItem.objects.exists()
    assert staff_client.post(mark, {"step": "schedule"}).status_code == 404
    assert (
        staff_client.post(reverse("syllabrary:new_term_mark", args=["nope"]), {"step": "template"}).status_code == 404
    )


def test_new_term_steps_tick_from_live_data(term_data, settings):
    settings.SSO_ENABLED = True
    settings.SIS_SYNC_TERMS = []
    owner = get_user_model().objects.create_user("alex", password="x")
    sections = list(Section.objects.filter(term=term_data, listed=True))
    template = SyllabusTemplate.default()
    for sec in sections:
        s = Syllabus.objects.create(
            course=sec.course, term=term_data, template=template, owner=owner, status=Syllabus.Status.PUBLISHED
        )
        s.sections.set([sec])
    SharedSection.objects.create(name="Accessibility", section_key="policies", text="<p>Text</p>")
    by_key = {s.key: s for s in new_term.steps(term_data)}
    assert by_key["schedule"].done and not by_key["schedule"].warning
    assert by_key["logins"].done and "Single sign-on" in by_key["logins"].detail
    assert by_key["progress"].done and f"{len(sections)} of {len(sections)} sections" in by_key["progress"].detail
    assert "1 shared statement in use, last changed" in by_key["shared-text"].detail
    assert by_key["dates"].done == (term_data.start_date is not None and term_data.end_date is not None)


@pytest.mark.django_db
def test_new_term_empty_term_and_logins():
    settings_term = Term.objects.create(code="T9", name="Term Nine")
    by_key = {s.key: s for s in new_term.steps(settings_term)}
    assert not by_key["schedule"].done and "No sections" in by_key["schedule"].detail
    assert not by_key["dates"].done
    assert not by_key["progress"].done and "Nothing to follow" in by_key["progress"].detail
    assert "no syllabus template" in by_key["template"].detail


def test_choose_term(term_data):
    assert new_term.choose_term(SPRING) == term_data
    assert new_term.choose_term("nope") is not None
    Term.objects.create(code="FUTURE", name="Future", start_date=timezone.localdate() + timedelta(days=1))
    assert new_term.choose_term().code == "FUTURE"


def test_reminder_text(term_data):
    text = new_term.reminder_text(term_data, "https://syllabus.example.edu", "the Help Desk")
    assert "https://syllabus.example.edu/my/" in text and "Contact the Help Desk" in text
    assert "[your Syllabrary address]" in new_term.reminder_text(term_data, "")


def test_instructor_list_download(staff_client, term_data):
    Instructor.objects.filter(sections__term=term_data).update(email="")
    first = Instructor.objects.filter(sections__term=term_data).first()
    first.name, first.email = "=cmd()", "prof@example.edu"
    first.save()
    resp = staff_client.get(reverse("syllabrary:new_term_instructors", args=[SPRING]))
    assert resp["Content-Disposition"] == f'attachment; filename="instructors-{SPRING}.csv"'
    rows = list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))
    assert rows[0] == ["name", "email", "has login"]
    assert ["'=cmd()", "prof@example.edu", "no"] in rows
    assert AuditEvent.objects.filter(event="export.term_instructors").exists()


def test_instructor_admin_login_filter(admin_client, term_data):
    url = reverse("admin:syllabrary_instructor_changelist")
    assert admin_client.get(url, {"has_login": "no"}).status_code == 200
    assert admin_client.get(url, {"has_login": "yes"}).status_code == 200


def test_get_started_links_to_the_new_pages(staff_client):
    page = staff_client.get(reverse("syllabrary:get_started")).content.decode()
    assert reverse("syllabrary:new_term") in page and reverse("syllabrary:site_check") in page


def test_health_alert_admin_is_read_only(admin_client):
    HealthAlert.objects.create(key="backups", title="Backups")
    assert admin_client.get(reverse("admin:syllabrary_healthalert_changelist")).status_code == 200
    assert admin_client.get(reverse("admin:syllabrary_healthalert_add")).status_code == 403
