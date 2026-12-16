"""Pieces that make the same code run on servers, Windows and cloud platforms."""

import subprocess
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from config.settings import load_env_file
from syllabrary.models import SyllabusTemplate


@pytest.mark.django_db
def test_healthz_answers_for_any_host(client):
    r = client.get("/healthz", HTTP_HOST="10.0.3.7")
    assert r.status_code == 200
    assert r.content == b"ok"


def test_env_file_fills_missing_settings_only(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text(
        '# note\nSYL_TEST_A=one\nSYL_TEST_B="two words"\nSYL_TEST_C=from-file\n\nnot a setting\n', encoding="utf-8"
    )
    monkeypatch.delenv("SYL_TEST_A", raising=False)
    monkeypatch.delenv("SYL_TEST_B", raising=False)
    monkeypatch.setenv("SYL_TEST_C", "from-env")
    load_env_file(f)
    import os

    assert os.environ["SYL_TEST_A"] == "one"
    assert os.environ["SYL_TEST_B"] == "two words"
    assert os.environ["SYL_TEST_C"] == "from-env"
    for k in ("SYL_TEST_A", "SYL_TEST_B"):
        monkeypatch.delenv(k)


def test_missing_env_file_is_fine(tmp_path):
    load_env_file(tmp_path / "nope.env")


@pytest.mark.django_db
def test_setup_site_creates_admin_and_template_once(monkeypatch):
    monkeypatch.setenv("DJANGO_SUPERUSER_USERNAME", "firstadmin")
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "A-long-pass-phrase-9")
    call_command("setup_site")
    call_command("setup_site")
    user = get_user_model().objects.get(username="firstadmin")
    assert user.is_superuser and user.check_password("A-long-pass-phrase-9")
    assert SyllabusTemplate.objects.count() == 1


@pytest.mark.django_db
def test_setup_site_never_changes_an_existing_admin_or_template(monkeypatch):
    User = get_user_model()
    User.objects.create_superuser("firstadmin", "", "Original-pass-123")
    SyllabusTemplate.objects.create(name="Ours", is_default=True)
    monkeypatch.setenv("DJANGO_SUPERUSER_USERNAME", "firstadmin")
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "Different-pass-456")
    call_command("setup_site")
    assert User.objects.get(username="firstadmin").check_password("Original-pass-123")
    assert list(SyllabusTemplate.objects.values_list("name", flat=True)) == ["Ours"]


@pytest.mark.django_db
def test_setup_site_can_skip_the_starter_template(monkeypatch):
    monkeypatch.delenv("DJANGO_SUPERUSER_USERNAME", raising=False)
    monkeypatch.setenv("SYLLABRARY_STARTER_TEMPLATE", "false")
    call_command("setup_site")
    assert not SyllabusTemplate.objects.exists()


def test_mssql_url_uses_microsoft_backend(monkeypatch):
    import importlib

    import config.settings as s

    monkeypatch.setenv("DATABASE_URL", "mssql://u:p@db.example.edu:1433/syllabrary")
    monkeypatch.setenv("DJANGO_DEBUG", "true")
    try:
        importlib.reload(s)
        assert s.DATABASES["default"]["ENGINE"] == "mssql"
        assert s.DATABASES["default"]["OPTIONS"]["python_driver"] == "mssql_python"
    finally:
        monkeypatch.delenv("DATABASE_URL")
        importlib.reload(s)


ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = [ROOT / "syllabrary.sh", ROOT / "deploy" / "linux" / "syllabrary-service.sh"]


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_helper_scripts_parse_and_offer_safe_restore_and_update(script):
    subprocess.run(["bash", "-n", str(script)], check=True)
    text = script.read_text()
    assert "--with-files" in text and ".env.from-backup" in text  # never overwrites .env
    assert "VERSION.txt" in text and "compare_versions" in text
    assert "--to" in text and "tag -l 'v*'" in text  # updates follow releases
    # Both install paths offer the same safety net.
    for needle in ("cmd_verify_backup", "offsite_copy", "cmd_sso", "cmd_support_bundle", "record_backup --verified"):
        assert needle in text, needle


def test_service_restore_runs_as_the_app_database_login():
    text = SCRIPTS[1].read_text()
    assert "-c 'SET ROLE syllabrary' -f \"$work/database.sql\"" in text
