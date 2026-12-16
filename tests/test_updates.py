"""Automatic updates: what the update job reports, the Site check line, and the report email."""

import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from django.core import mail as outbox
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from syllabrary import sitecheck, updates
from syllabrary.models import Heartbeat

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def email_on(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.ALERT_EMAILS = ["it@example.edu"]
    settings.DEFAULT_FROM_EMAIL = "syllabus@example.edu"


@pytest.mark.django_db
def test_no_report_yet_is_information_only():
    assert sitecheck.updates_check().status == sitecheck.INFO


@pytest.mark.django_db
def test_installed_update_is_recorded_and_emailed(email_on):
    call_command(
        "record_update",
        "--result",
        "installed",
        "--from",
        "v0.9.1-alpha",
        "--to",
        "v0.9.2-alpha",
        "--newest",
        "0.9.2-alpha",
        "--mode",
        "all",
        "--email",
    )
    check = sitecheck.updates_check()
    assert check.status == sitecheck.OK
    assert "0.9.1-alpha to 0.9.2-alpha" in check.summary
    assert len(outbox.outbox) == 1
    assert "Installed a new version" in outbox.outbox[0].subject


@pytest.mark.django_db
def test_current_is_not_emailed(email_on):
    call_command("record_update", "--result", "current", "--to", "0.9.2-alpha", "--mode", "all", "--email")
    assert outbox.outbox == []


@pytest.mark.django_db
def test_held_release_is_emailed_once(email_on):
    args = [
        "record_update",
        "--result",
        "held",
        "--to",
        "0.9.2-alpha",
        "--mode",
        "fixes",
        "--email",
        "--note",
        "v0.10.0-alpha is a feature release.",
    ]
    call_command(*args)
    call_command(*args)
    assert len(outbox.outbox) == 1
    assert sitecheck.updates_check().status == sitecheck.WARN


@pytest.mark.django_db
def test_rolled_back_is_a_warning_and_failed_is_an_alert(email_on):
    call_command(
        "record_update", "--result", "rolled-back", "--from", "0.9.1-alpha", "--to", "0.9.2-alpha", "--mode", "all"
    )
    check = sitecheck.updates_check()
    assert check.status == sitecheck.WARN and "Nothing was lost" in check.summary
    call_command("record_update", "--result", "failed", "--from", "0.9.1-alpha", "--mode", "all")
    check = sitecheck.updates_check()
    assert check.status == sitecheck.FAIL and check.alert
    assert any(c.key == "updates" for c in sitecheck.alert_checks())


@pytest.mark.django_db
def test_late_job_and_available_version_warn():
    updates.save(updates.UpdateReport(result="current", current="0.9.1-alpha", newest="0.9.1-alpha", mode="all"))
    Heartbeat.objects.filter(key=Heartbeat.UPDATE).update(last=timezone.now() - timedelta(days=12))
    assert "every Sunday" in sitecheck.updates_check().summary
    updates.save(updates.UpdateReport(result="current", current="0.9.1-alpha", newest="0.10.0-alpha", mode="security"))
    check = sitecheck.updates_check()
    assert check.status == sitecheck.WARN and "0.10.0-alpha is available" in check.summary


@pytest.mark.django_db
def test_admin_home_shows_site_health(admin_client):
    response = admin_client.get(reverse("admin:index"))
    assert b"Site health" in response.content
    assert reverse("syllabrary:site_check").encode() in response.content


# --- The helper script's choice of release ---------------------------------------------


def _repo(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    run = lambda *a, **kw: subprocess.run(a, cwd=repo, check=True, capture_output=True, **kw)  # noqa: E731
    run("git", "init", "-q")
    run("git", "config", "user.email", "t@example.edu")
    run("git", "config", "user.name", "t")
    old = "2026-01-01T12:00:00"
    recent = timezone.now().strftime("%Y-%m-%dT%H:%M:%S")
    for version, notes, when in [
        ("0.9.1-alpha", "### Fixed", old),
        ("0.9.2-alpha", "### Fixed", recent),
        ("0.10.0-alpha", "### Added", old),
        ("0.11.0-alpha", "### Upgrading\n- a step", old),
        ("0.12.0-alpha", "### Added", old),
        ("1.0.0", "### Added", old),
    ]:
        (repo / "CHANGELOG.md").write_text(f"# Changelog\n\n## [{version}] - x\n\n{notes}\n\n## [0.0.1] - x\n")
        run("git", "add", "-A")
        env = {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
        import os

        run("git", "commit", "-qm", version, env={**os.environ, **env})
        run("git", "tag", f"v{version}")
    return repo


def _target(repo, current, mode):
    script = ROOT / "syllabrary.sh"
    functions = subprocess.run(
        ["sed", "-n", "/^version_parts()/,/^# record_update/p", str(script)], capture_output=True, text=True, check=True
    ).stdout
    program = (
        "note(){ :; }; env_get(){ :; }\n"
        + functions
        + f'\nt="$(auto_target {current} {mode})"; auto_target {current} {mode} >/dev/null; echo "$t|$AUTO_HELD"'
    )
    out = subprocess.run(["bash", "-c", program], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
    return out.split("|", 1)


@pytest.mark.skipif(subprocess.run(["bash", "-c", "true"], capture_output=True).returncode != 0, reason="needs bash")
def test_auto_update_never_skips_steps_by_hand(tmp_path):
    repo = _repo(tmp_path)
    # A fix release is taken at once, however new.
    assert _target(repo, "0.9.1-alpha", "fixes")[0] == "v0.9.2-alpha"
    # fixes never takes a feature release.
    target, held = _target(repo, "0.9.2-alpha", "fixes")
    assert target == "" and "feature release" in held
    # all takes feature releases, but stops before one with "Upgrading" steps...
    target, held = _target(repo, "0.9.1-alpha", "all")
    assert target == "v0.10.0-alpha" and "steps to do by hand" in held
    # ...and never jumps past it to a later release.
    assert _target(repo, "0.10.0-alpha", "all")[0] == ""
    # A new major version is never automatic.
    target, held = _target(repo, "0.12.0-alpha", "all")
    assert target == "" and "major version" in held


@pytest.mark.django_db
def test_a_long_messy_note_still_stores_readable_json():
    """The stored report is capped at 500 characters; the cut must not break the JSON."""
    from syllabrary import updates
    from syllabrary.models import Heartbeat

    note = ('a "quoted" \\ backslashed line of log output. ' * 10)[:300]
    updates.save(
        updates.UpdateReport(
            result="rolled-back", current="0.9.1", previous="0.9.1", newest="0.9.2", mode="all", note=note
        )
    )
    found = updates.last()
    assert found is not None
    report, _ = found
    assert report.result == "rolled-back"
    assert report.note.startswith('a "quoted"')
    assert len(Heartbeat.get(Heartbeat.UPDATE).detail) <= 500
