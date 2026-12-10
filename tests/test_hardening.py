"""Sign-in throttling and production settings checks."""

import os
import subprocess
import sys

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@override_settings(LOGIN_MAX_FAILURES=3, LOGIN_LOCKOUT_MINUTES=15)
def test_sign_in_pauses_after_repeated_failures(client, django_user_model):
    django_user_model.objects.create_user("pat", password="Right-pass-123")
    for _ in range(3):
        resp = client.post(reverse("login"), {"username": "pat", "password": "wrong"})
        assert resp.status_code == 200 and "Check your username and password" in resp.content.decode()
    resp = client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"})
    assert "Too many failed sign-in attempts" in resp.content.decode()
    assert "_auth_user_id" not in client.session


@override_settings(LOGIN_MAX_FAILURES=3)
def test_successful_sign_in_resets_the_count(client, django_user_model):
    django_user_model.objects.create_user("pat", password="Right-pass-123")
    for _ in range(2):
        client.post(reverse("login"), {"username": "pat", "password": "wrong"})
    assert client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"}).status_code == 302
    client.logout()
    client.post(reverse("login"), {"username": "pat", "password": "wrong"})
    resp = client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"})
    assert resp.status_code == 302


@override_settings(LOGIN_MAX_FAILURES=2)
def test_admin_sign_in_is_throttled_too(client, django_user_model):
    django_user_model.objects.create_superuser("boss", "", "Right-pass-123")
    for _ in range(2):
        client.post(reverse("admin:login"), {"username": "boss", "password": "wrong"})
    resp = client.post(reverse("admin:login"), {"username": "boss", "password": "Right-pass-123"})
    assert resp.status_code == 200 and "Too many failed sign-in attempts" in resp.content.decode()


@override_settings(LOGIN_MAX_FAILURES=2)
def test_failure_counts_survive_a_cache_reset(client, django_user_model):
    """Counts live in the database, shared by every worker and kept across restarts."""
    django_user_model.objects.create_user("pat", password="Right-pass-123")
    client.post(reverse("login"), {"username": "pat", "password": "wrong"})
    cache.clear()  # what a new worker process, or a restart, would start with
    client.post(reverse("login"), {"username": "pat", "password": "wrong"})
    resp = client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"})
    assert "Too many failed sign-in attempts" in resp.content.decode()


@override_settings(LOGIN_MAX_FAILURES=100, LOGIN_MAX_FAILURES_PER_IP=3)
def test_one_address_trying_many_usernames_is_paused(client, django_user_model):
    django_user_model.objects.create_user("pat", password="Right-pass-123")
    for name in ["a", "b", "c"]:
        client.post(reverse("login"), {"username": name, "password": "wrong"}, REMOTE_ADDR="10.0.0.9")
    blocked = client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"}, REMOTE_ADDR="10.0.0.9")
    assert "Too many failed sign-in attempts" in blocked.content.decode()
    # Someone at another address is not affected.
    ok = client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"}, REMOTE_ADDR="10.0.0.10")
    assert ok.status_code == 302


@override_settings(LOGIN_MAX_FAILURES=2, LOGIN_LOCKOUT_MINUTES=5)
def test_pauses_are_short_and_grow_to_a_limit(db):
    from datetime import timedelta

    from django.utils import timezone

    from syllabrary import login_throttle as lt
    from syllabrary.models import LoginThrottle

    assert [lt.pause_seconds(n) for n in range(1, 6)] == [60, 120, 240, 300, 300]
    lt.record_failure("boss", "10.0.0.1")
    lt.record_failure("boss", "10.0.0.2")
    wait = lt.locked_seconds("boss")
    assert 55 <= wait <= 60  # the first pause is one minute, not the full LOGIN_LOCKOUT_MINUTES
    # Tries during a pause don't count or extend it.
    lt.record_failure("boss", "10.0.0.3")
    row = LoginThrottle.objects.get(key=lt.username_key("boss"))
    assert row.failures == 0 and row.lockouts == 1
    # The next pause is longer.
    LoginThrottle.objects.filter(pk=row.pk).update(locked_until=timezone.now() - timedelta(seconds=1))
    lt.record_failure("boss", "10.0.0.4")
    lt.record_failure("boss", "10.0.0.5")
    assert 115 <= lt.locked_seconds("boss") <= 120


@override_settings(LOGIN_MAX_FAILURES=1)
def test_unlock_login_command(client, django_user_model):
    from django.core.management import call_command

    django_user_model.objects.create_superuser("boss", "", "Right-pass-123")
    client.post(reverse("admin:login"), {"username": "boss", "password": "wrong"})
    call_command("unlock_login", "boss")
    resp = client.post(reverse("admin:login"), {"username": "boss", "password": "Right-pass-123"})
    assert resp.status_code == 302


@pytest.mark.parametrize(
    "behind, count, header, expected",
    [
        (False, 1, "1.1.1.1", "10.0.0.1"),  # not behind a proxy: the header is ignored
        (True, 1, "6.6.6.6, 1.1.1.1", "1.1.1.1"),  # the visitor wrote 6.6.6.6 themselves
        (True, 2, "6.6.6.6, 1.1.1.1, 172.16.0.5", "1.1.1.1"),  # load balancer, then Caddy
        (True, 2, "1.1.1.1", "1.1.1.1"),
        (True, 0, "1.1.1.1", "10.0.0.1"),  # 0: trust no header
        (True, 1, "", "10.0.0.1"),
    ],
)
def test_client_ip_uses_trusted_proxy_count(behind, count, header, expected):
    from django.test import RequestFactory

    from syllabrary.audit import client_ip

    request = RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR=header)
    with override_settings(DJANGO_BEHIND_HTTPS_PROXY=behind, TRUSTED_PROXY_COUNT=count):
        assert client_ip(request) == expected


@pytest.mark.parametrize("key", ["change-me-to-a-long-random-string", "short"])
def test_production_refuses_example_or_short_secret_key(key):
    env = {**os.environ, "DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": key}
    code = "import config.settings"
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert result.returncode != 0 and "DJANGO_SECRET_KEY" in result.stderr


def test_production_accepts_a_real_secret_key():
    env = {**os.environ, "DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": "x" * 50}
    result = subprocess.run([sys.executable, "-c", "import config.settings"], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_https_warning_when_debug_is_off():
    from syllabrary.apps import check_https_settings

    with override_settings(DEBUG=False, DJANGO_BEHIND_HTTPS_PROXY=False, SECURE_SSL_REDIRECT=False):
        assert [w.id for w in check_https_settings()] == ["syllabrary.W002"]
    with override_settings(DEBUG=False, DJANGO_BEHIND_HTTPS_PROXY=True, SECURE_SSL_REDIRECT=False):
        assert check_https_settings() == []
    with override_settings(DEBUG=True, DJANGO_BEHIND_HTTPS_PROXY=False, SECURE_SSL_REDIRECT=False):
        assert check_https_settings() == []


def test_compose_has_no_default_database_password():
    from pathlib import Path

    compose = (Path(__file__).resolve().parent.parent / "docker-compose.yml").read_text()
    assert "${POSTGRES_PASSWORD:?" in compose and "POSTGRES_PASSWORD:-" not in compose
