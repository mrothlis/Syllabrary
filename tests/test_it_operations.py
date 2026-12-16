"""Things that keep running Syllabrary a light, safe job for IT: environments,
the smoke test, preparing a test copy, and the update/rollback helpers."""

import io
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse

from integrations.models import LTIKey
from syllabrary import audit, release, sitecheck
from syllabrary.models import AuditEvent, DirectoryPerson, Heartbeat, Instructor

ROOT = Path(__file__).resolve().parent.parent


# --- Environments ---------------------------------------------------------------------


@pytest.mark.django_db
def test_production_has_no_banner_and_no_noindex(client, settings):
    settings.SYLLABRARY_ENVIRONMENT = "production"
    response = client.get(reverse("syllabrary:browse"))
    assert b"env-banner" not in response.content
    assert "X-Robots-Tag" not in response.headers


@pytest.mark.django_db
@pytest.mark.parametrize("env", ["test", "development"])
def test_test_copies_say_so_on_every_page(client, settings, env):
    settings.SYLLABRARY_ENVIRONMENT = env
    response = client.get(reverse("syllabrary:browse"))
    text = response.content.decode()
    assert f"{env.upper()} SITE." in text
    assert response.headers["X-Robots-Tag"] == "noindex, nofollow"


@pytest.mark.django_db
def test_site_check_shows_version_and_environment(settings):
    settings.SYLLABRARY_ENVIRONMENT = "test"
    check = sitecheck.version()
    assert check.status == sitecheck.OK
    assert release.version() in check.summary
    assert "test copy" in check.summary
    assert sitecheck.run_all(check_certificate=False)[0].key == "version"


def test_version_comes_from_pyproject(monkeypatch):
    text = (ROOT / "pyproject.toml").read_text()
    assert release.version() == re.search(r'^version = "([^"]+)"', text, re.M).group(1)
    monkeypatch.setenv("SYLLABRARY_BUILD", "abc1234 2026-12-14")
    assert release.describe() == f"{release.version()} (abc1234 2026-12-14)"


def test_unknown_environment_refuses_to_start():
    result = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=ROOT,
        env={
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "SYLLABRARY_ENV_FILE": "",
            "DJANGO_DEBUG": "true",
            "SYLLABRARY_ENVIRONMENT": "staging",
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "SYLLABRARY_ENVIRONMENT must be production, test or development" in result.stderr


# --- Smoke test -----------------------------------------------------------------------


class _Proxy(BaseHTTPRequestHandler):
    """Passes requests to Django's test client, so smoke_test can talk HTTP to a real socket."""

    broken = set()

    def do_GET(self):  # noqa: N802
        if self.path in self.broken:
            self.send_response(500)
            self.end_headers()
            return
        headers = {f"HTTP_{k.upper().replace('-', '_')}": v for k, v in self.headers.items() if k.lower() != "host"}
        response = Client().get(self.path, HTTP_HOST=self.headers.get("Host", "localhost"), **headers)
        self.send_response(response.status_code)
        for name, value in response.items():
            self.send_header(name, value)
        self.end_headers()
        body = b"".join(response) if response.streaming else response.content
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def live(transactional_db, settings):
    settings.ALLOWED_HOSTS = ["syllabus.example.edu", "localhost", "127.0.0.1"]
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Proxy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    _Proxy.broken = set()
    server.shutdown()


def _stylesheet_ok(monkeypatch):
    # Static files aren't served by the test client; pretend the stylesheet answers.
    from syllabrary.management.commands import smoke_test

    original = smoke_test.Command.fetch

    def fetch(self, url, headers=None):
        if "/static/" in url:
            return 200, {}, ""
        return original(self, url, headers)

    monkeypatch.setattr(smoke_test.Command, "fetch", fetch)


def test_smoke_test_passes_on_a_working_site(live, monkeypatch):
    _stylesheet_ok(monkeypatch)
    out = io.StringIO()
    call_command("smoke_test", url=live, stdout=out)
    text = out.getvalue()
    assert "Every check passed." in text
    assert "FAIL" not in text
    assert "Security policy header" in text


def test_smoke_test_fails_when_a_page_breaks(live, monkeypatch):
    _stylesheet_ok(monkeypatch)
    _Proxy.broken = {"/"}
    out = io.StringIO()
    with pytest.raises(CommandError, match="check\\(s\\) failed"):
        call_command("smoke_test", url=live, stdout=out)
    assert "FAIL  Home page" in out.getvalue()


def test_smoke_test_fails_when_nothing_answers(db):
    out = io.StringIO()
    with pytest.raises(CommandError):
        call_command("smoke_test", url="http://127.0.0.1:9", timeout=2, stdout=out)
    assert "FAIL  Web server and database answer" in out.getvalue()


def test_smoke_test_is_not_an_audited_change():
    assert "smoke_test" in audit.READ_ONLY_COMMANDS


# --- prepare_test_copy ----------------------------------------------------------------


@pytest.mark.django_db
def test_prepare_test_copy_refuses_in_production(settings):
    settings.SYLLABRARY_ENVIRONMENT = "production"
    with pytest.raises(CommandError, match="production"):
        call_command("prepare_test_copy", stdout=io.StringIO())


@pytest.mark.django_db
def test_prepare_test_copy_signs_out_rotates_keys_and_clears_history(settings, client):
    from integrations.lms import keys

    settings.SYLLABRARY_ENVIRONMENT = "test"
    old = keys.signing_key()
    admin = get_user_model().objects.create_superuser("boss", "boss@example.edu", "pw-0123456789")
    client.force_login(admin)
    Heartbeat.beat(Heartbeat.BACKUP, detail="prod backup")
    assert Session.objects.exists()
    call_command("prepare_test_copy", stdout=io.StringIO())
    assert not Session.objects.exists()
    assert list(LTIKey.objects.values_list("kid", flat=True)) != [old.kid]
    assert LTIKey.objects.count() == 1
    assert not Heartbeat.objects.exists()
    assert AuditEvent.objects.filter(event="test_copy.prepared").exists()


@pytest.mark.django_db
def test_prepare_test_copy_anonymize(settings):
    settings.SYLLABRARY_ENVIRONMENT = "development"
    users = get_user_model().objects
    admin = users.create_superuser("boss", "boss@example.edu", "pw-0123456789")
    faculty = users.create_user("pat", "pat.real@example.edu", "pw-0123456789", first_name="Pat", last_name="Real")
    teacher = Instructor.objects.create(external_id="900", name="Pat Real", email="pat.real@example.edu", user=faculty)
    person = DirectoryPerson.objects.create(institution_id="900", email="pat.real@example.edu", sso_id="preal")
    audit.record("something.happened", user=faculty)
    call_command("prepare_test_copy", anonymize=True, stdout=io.StringIO())
    faculty.refresh_from_db()
    admin.refresh_from_db()
    teacher.refresh_from_db()
    person.refresh_from_db()
    assert faculty.email.endswith("@example.invalid") and faculty.last_name != "Real"
    assert admin.email == "boss@example.edu"
    assert teacher.email.endswith("@example.invalid") and teacher.name == "Pat Real"
    assert person.email.endswith("@example.invalid") and person.sso_id != "preal"
    events = list(AuditEvent.objects.order_by("id").values_list("event", flat=True))
    assert events[0] == "test_copy.prepared" and "something.happened" not in events
    call_command("verify_audit_log", stdout=io.StringIO())  # the new trail is intact


# --- Helper scripts and release files -----------------------------------------------


def test_helper_offers_rollback_and_smoke_test():
    text = (ROOT / "syllabrary.sh").read_text()
    for needle in ("rollback)", "smoke-test)", "--patches-only", "verify_app", "rollback_to", 'esac; exit "$?"'):
        assert needle in text


def test_compose_runs_the_app_read_only_with_the_chosen_image():
    text = (ROOT / "docker-compose.yml").read_text()
    assert "read_only: true" in text
    assert "image: ${SYLLABRARY_IMAGE:-syllabrary}:${SYLLABRARY_TAG:-local}" in text


def test_release_workflow_signs_scans_and_attaches_an_sbom():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    for needle in (
        "cosign sign",
        "attest-build-provenance",
        "anchore/scan-action",
        "sbom-action",
        "ghcr.io",
        "smoke.sh",
    ):
        assert needle in text
    # Every action is pinned to a full commit.
    for line in re.findall(r"uses: (\S+)", text):
        assert re.search(r"@[0-9a-f]{40}$", line), line
