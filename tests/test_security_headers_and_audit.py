"""Browser security headers, session settings and the audit trail."""

import json
import logging

import pytest
from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.test import override_settings
from django.urls import reverse

from integrations.lms import lti13
from integrations.sis.banner_ssb import BannerError, BannerSSBAdapter
from syllabrary.log_format import JSONFormatter
from syllabrary.models import Syllabus
from syllabrary.security_headers import build_policy
from tests.test_editor import _start
from tests.test_editor import setup as setup  # noqa: F401 (fixture)


@pytest.mark.django_db
def test_pages_get_a_content_security_policy(client):
    resp = client.get(reverse("syllabrary:browse"))
    policy = resp.headers["Content-Security-Policy"]
    assert "script-src 'self'" in policy and "object-src 'none'" in policy
    assert "frame-ancestors 'self'" in policy
    assert "unsafe-eval" not in policy and "script-src 'self' 'unsafe-inline'" not in policy
    assert resp.headers["Permissions-Policy"].startswith("camera=()")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"


@pytest.mark.django_db
def test_non_html_responses_get_no_policy(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200 and "Content-Security-Policy" not in resp.headers


@pytest.mark.django_db
@override_settings(CSP_POLICY="default-src 'self'; frame-ancestors 'none'", CSP_REPORT_ONLY=True)
def test_policy_can_be_replaced_and_report_only(client):
    resp = client.get(reverse("syllabrary:browse"))
    assert "Content-Security-Policy" not in resp.headers
    assert resp.headers["Content-Security-Policy-Report-Only"] == "default-src 'self'; frame-ancestors 'none'"


def test_every_pdf_response_is_sandboxed(rf):
    from django.http import HttpResponse

    from syllabrary.security_headers import SecurityHeadersMiddleware

    resp = SecurityHeadersMiddleware(lambda r: HttpResponse(b"%PDF-1.7", content_type="application/pdf"))(
        rf.get("/x.pdf")
    )
    assert resp["Content-Security-Policy"] == "sandbox" and resp["X-Content-Type-Options"] == "nosniff"


def test_lms_frame_ancestors_are_added_to_the_policy():
    policy = build_policy(["https://lms.example.edu"])
    assert "frame-ancestors 'self' https://lms.example.edu" in policy
    assert "script-src 'self'" in policy


def test_no_inline_scripts_in_templates():
    """The policy forbids inline scripts, so templates must load script files."""
    import re
    from pathlib import Path

    root = Path(settings.BASE_DIR)
    offenders = []
    for path in [*root.glob("templates/**/*.html"), *root.glob("*/templates/**/*.html")]:
        text = path.read_text(encoding="utf-8")
        for tag in re.findall(r"<script\b[^>]*>", text):
            if "src=" not in tag and "application/json" not in tag:
                offenders.append(f"{path.relative_to(root)}: {tag}")
        if re.search(r"\son[a-z]+=\"", text):
            offenders.append(f"{path.relative_to(root)}: inline event handler")
    assert not offenders


def test_sessions_expire_and_messages_stay_on_the_server():
    assert settings.SESSION_COOKIE_AGE == 24 * 3600 and settings.SESSION_SAVE_EVERY_REQUEST
    assert settings.SESSION_COOKIE_HTTPONLY
    assert settings.MESSAGE_STORAGE.endswith("SessionStorage")


def test_brand_colour_must_contrast_with_white_text(db):
    from django.core.exceptions import ValidationError

    from syllabrary.models import SiteSettings, contrast_with_white

    assert round(contrast_with_white("#000000"), 1) == 21.0 and round(contrast_with_white("#ffffff"), 1) == 1.0
    site = SiteSettings.load()
    site.primary_color = "#1d3c6e"
    site.full_clean()
    site.primary_color = "#ffcc00"
    with pytest.raises(ValidationError, match="contrast"):
        site.full_clean()


def test_key_set_and_banner_urls_must_be_web_addresses():
    with pytest.raises(ValueError):
        lti13._fetch_jwks("file:///etc/passwd")
    with pytest.raises(BannerError):
        BannerSSBAdapter(base_url="file:///etc/passwd")


# --- Audit trail -------------------------------------------------------------------


def _audit_lines(caplog):
    return [r.getMessage() for r in caplog.records if r.name == "syllabrary.audit"]


@pytest.mark.django_db
def test_sign_ins_and_failures_are_audited(client, django_user_model, caplog):
    caplog.set_level(logging.INFO, logger="syllabrary.audit")
    django_user_model.objects.create_user("pat", password="Right-pass-123")
    client.post(reverse("login"), {"username": "pat", "password": "wrong-one"})
    client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"})
    client.post(reverse("logout"))
    lines = _audit_lines(caplog)
    assert any("event=auth.login_failed" in line and "username=pat" in line for line in lines)
    assert any("event=auth.login " in line and "user=pat" in line for line in lines)
    assert any("event=auth.logout" in line for line in lines)
    assert not any("wrong-one" in line or "Right-pass" in line for line in lines)


@pytest.mark.django_db
def test_publishing_is_audited(client, setup, caplog):  # noqa: F811
    caplog.set_level(logging.INFO, logger="syllabrary.audit")
    _start(client, setup, ["20001"])
    s = Syllabus.objects.get()
    for n, _sec in enumerate(s.template.sections.all(), start=1):
        client.post(reverse("syllabrary:edit_step", args=[s.uuid, n]), {"answer": "x", "action": "next"})
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    assert any("event=syllabus.published" in line and "user=alex" in line for line in _audit_lines(caplog))


@pytest.mark.django_db
def test_admin_unpublish_goes_into_admin_history_and_audit(client, setup, django_user_model, caplog):  # noqa: F811
    caplog.set_level(logging.INFO, logger="syllabrary.audit")
    _start(client, setup, ["20001"])
    s = Syllabus.objects.get()
    s.publish(by=setup)
    admin = django_user_model.objects.create_superuser("boss", "", "Right-pass-123")
    client.force_login(admin)
    client.post(
        reverse("admin:syllabrary_syllabus_changelist"),
        {"action": "unpublish_selected", "_selected_action": [s.pk]},
    )
    s.refresh_from_db()
    assert s.status == Syllabus.Status.DRAFT
    entry = LogEntry.objects.get(object_id=str(s.pk))
    assert "Unpublished" in entry.get_change_message() and entry.user == admin
    assert any("event=admin.changed" in line and "user=boss" in line for line in _audit_lines(caplog))


def test_json_log_lines_carry_audit_fields():
    record = logging.LogRecord("syllabrary.audit", logging.INFO, __file__, 1, "audit event=x", None, None)
    record.audit = {"event": "x", "user": "pat"}
    data = json.loads(JSONFormatter().format(record))
    assert data["audit"] == {"event": "x", "user": "pat"} and data["level"] == "INFO"


# --- Audit trail in the database ------------------------------------------------------


@pytest.mark.django_db
def test_events_are_stored_chained_and_verifiable(client, django_user_model):
    from django.core.management import call_command

    from syllabrary.models import AuditEvent

    django_user_model.objects.create_user("pat", password="Right-pass-123")
    client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"})
    events = list(AuditEvent.objects.order_by("id"))
    assert [e.event for e in events][-1] == "auth.login"
    assert all(e.hash == e.compute_hash() for e in events)
    assert all(b.prev_hash == a.hash for a, b in zip(events, events[1:], strict=False))
    call_command("verify_audit_log")


@pytest.mark.django_db
def test_events_cannot_be_changed_or_deleted_and_tampering_is_detected(django_user_model):
    from django.core.exceptions import ValidationError
    from django.core.management import CommandError, call_command

    from syllabrary.models import AuditEvent

    django_user_model.objects.create_user("pat", password="Right-pass-123")
    django_user_model.objects.create_user("sam", password="Right-pass-123")
    event = AuditEvent.objects.filter(event="user.created").first()
    event.username = "someone-else"
    with pytest.raises(ValidationError):
        event.save()
    with pytest.raises(ValidationError):
        event.delete()
    # Someone with direct database access edits a row: verification notices.
    AuditEvent.objects.filter(pk=event.pk).update(object_repr="edited")
    with pytest.raises(CommandError):
        call_command("verify_audit_log")


@pytest.mark.django_db
def test_audit_events_are_read_only_in_admin_and_exportable(client, django_user_model):
    from syllabrary.models import AuditEvent

    admin = django_user_model.objects.create_superuser("boss", "", "Right-pass-123")
    client.force_login(admin)
    url = reverse("admin:syllabrary_auditevent_changelist")
    assert client.get(url).status_code == 200
    assert client.get(reverse("admin:syllabrary_auditevent_add")).status_code == 403
    event = AuditEvent.objects.first()
    resp = client.post(url, {"action": "export_csv", "_selected_action": [event.pk]})
    assert resp["Content-Type"].startswith("text/csv") and event.hash in resp.content.decode()
    assert AuditEvent.objects.filter(event="export.audit_csv", username="boss").exists()
    resp = client.post(url, {"action": "delete_selected", "_selected_action": [event.pk]})
    assert AuditEvent.objects.filter(pk=event.pk).exists()


@pytest.mark.django_db
def test_prune_keeps_recent_events_and_records_itself(django_user_model):
    from datetime import timedelta

    from django.core.management import call_command
    from django.utils import timezone

    from syllabrary.models import AuditEvent

    django_user_model.objects.create_user("pat", password="Right-pass-123")
    AuditEvent.objects.update(time=timezone.now() - timedelta(days=400))
    django_user_model.objects.create_user("sam", password="Right-pass-123")
    call_command("prune_audit_log", days=365)
    names = list(AuditEvent.objects.values_list("event", flat=True))
    assert "audit.pruned" in names and names.count("user.created") == 1
    call_command("prune_audit_log", days=0)  # 0 keeps everything


@pytest.mark.django_db
def test_roles_passwords_and_chairs_are_audited(django_user_model):
    from django.contrib.auth.models import Group

    from syllabrary.models import AuditEvent, Department

    user = django_user_model.objects.create_user("pat", password="Right-pass-123")
    user.is_staff = True
    user.save()
    user.set_password("Another-pass-456")
    user.save()
    user.groups.add(Group.objects.create(name="Reviewers"))
    dept = Department.objects.create(name="English", subjects="ENGL")
    dept.chairs.add(user)
    events = set(AuditEvent.objects.values_list("event", flat=True))
    assert {"user.created", "user.staff_changed", "user.password_changed", "user.groups_add"} <= events
    assert {"department.chairs_add", "data.added"} <= events
    assert not AuditEvent.objects.filter(details__icontains="Another-pass").exists()


@pytest.mark.django_db
def test_commands_are_audited_without_secrets():
    from django.core.management import call_command

    from syllabrary.models import AuditEvent

    call_command("load_starter_template")
    event = AuditEvent.objects.filter(event="command.run").latest("id")
    assert event.details["command"] == "load_starter_template" and event.details["outcome"] == "ok"
    assert event.username.startswith("command:")


@pytest.mark.django_db
def test_editing_and_compliance_export_are_audited(client, setup, django_user_model):  # noqa: F811
    from syllabrary.models import AuditEvent

    _start(client, setup, ["20001"])
    s = Syllabus.objects.get()
    client.post(reverse("syllabrary:edit_step", args=[s.uuid, 1]), {"answer": "x", "action": "save"})
    assert AuditEvent.objects.filter(event="syllabus.created", username="alex").exists()
    assert AuditEvent.objects.filter(event="syllabus.edited", username="alex").exists()
    admin = django_user_model.objects.create_superuser("boss", "", "Right-pass-123")
    client.force_login(admin)
    client.get(reverse("syllabrary:compliance_csv"))
    assert AuditEvent.objects.filter(event="export.compliance_csv", username="boss").exists()
