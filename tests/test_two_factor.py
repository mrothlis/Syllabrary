"""Two-factor sign-in: codes from an authenticator app after a password sign-in."""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from syllabrary import login_throttle, two_factor
from syllabrary.models import AuditEvent, LoginThrottle, TwoFactorDevice

PASSWORD = "a-Long-test-password-123"


def make_user(username="admin", staff=True, superuser=True):
    return get_user_model().objects.create_user(
        username, f"{username}@example.edu", PASSWORD, is_staff=staff, is_superuser=superuser
    )


def sign_in(client, username="admin", path="login"):
    return client.post(reverse(path), {"username": username, "password": PASSWORD})


def enroll(user):
    secret = two_factor.new_secret()
    codes = two_factor.new_recovery_codes()
    from django.utils import timezone

    TwoFactorDevice.objects.create(
        user=user, secret=secret, confirmed=timezone.now(), recovery_codes=two_factor.hash_codes(codes)
    )
    return secret, codes


# --- The codes themselves ---------------------------------------------------------


def test_codes_match_the_rfc_6238_test_vector():
    # RFC 6238 appendix B, SHA-1, key "12345678901234567890", at 59 seconds: 94287082 (8 digits).
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    assert two_factor.code_at(secret, 59 // 30) == "287082"  # the last six digits


def test_a_code_works_once_and_allows_clock_drift():
    secret = two_factor.new_secret()
    now = 1_800_000_000
    step = two_factor.current_step(now)
    assert two_factor.matching_step(secret, two_factor.code_at(secret, step), now=now) == step
    assert two_factor.matching_step(secret, two_factor.code_at(secret, step - 1), now=now) == step - 1
    assert two_factor.matching_step(secret, two_factor.code_at(secret, step - 3), now=now) is None
    # Already used: refused.
    assert two_factor.matching_step(secret, two_factor.code_at(secret, step), after=step, now=now) is None
    assert two_factor.matching_step(secret, "12345", now=now) is None


def test_setup_uri_and_qr():
    uri = two_factor.setup_uri("JBSWY3DPEHPK3PXP", "pat smith", "Example College")
    assert uri.startswith("otpauth://totp/Example%20College%3Apat%20smith?")
    assert "secret=JBSWY3DPEHPK3PXP" in uri
    assert two_factor.qr_svg(uri).startswith("<svg")


# --- Sign-in ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_without_an_app_is_sent_to_set_one_up(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    make_user()
    response = sign_in(client)
    assert response.status_code == 302
    # Every other page sends them to setup until it's done.
    response = client.get(reverse("admin:index"))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("two_factor_setup"))
    page = client.get(reverse("two_factor_setup"))
    assert page.status_code == 200
    assert b"<svg" in page.content
    secret = client.session["two_factor_new_secret"]
    done = client.post(reverse("two_factor_setup"), {"code": two_factor.code_at(secret, two_factor.current_step())})
    assert done.status_code == 200
    assert b"recovery codes" in done.content.lower()
    assert TwoFactorDevice.objects.get(user__username="admin").confirmed
    assert client.get(reverse("admin:index")).status_code == 200
    assert AuditEvent.objects.filter(event="auth.two_factor_set_up").exists()


@pytest.mark.django_db
def test_enrolled_admin_must_give_a_code(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    user = make_user()
    secret, _ = enroll(user)
    sign_in(client, path="admin:login")
    response = client.get(reverse("admin:index"))
    assert response["Location"].startswith(reverse("two_factor_verify"))
    wrong = client.post(reverse("two_factor_verify"), {"code": "000000"})
    assert wrong.status_code == 200 and b"didn" in wrong.content
    right = client.post(reverse("two_factor_verify"), {"code": two_factor.code_at(secret, two_factor.current_step())})
    assert right.status_code == 302
    assert client.get(reverse("admin:index")).status_code == 200


@pytest.mark.django_db
def test_recovery_code_works_once(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    user = make_user()
    _, codes = enroll(user)
    sign_in(client)
    assert client.post(reverse("two_factor_verify"), {"code": codes[0]}).status_code == 302
    assert TwoFactorDevice.objects.get(user=user).recovery_codes_left == 9
    client.logout()
    sign_in(client)
    again = client.post(reverse("two_factor_verify"), {"code": codes[0]})
    assert again.status_code == 200  # refused the second time


@pytest.mark.django_db
def test_too_many_wrong_codes_sign_the_person_out(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    enroll(make_user())
    sign_in(client)
    for _ in range(two_factor.MAX_FAILURES):
        response = client.post(reverse("two_factor_verify"), {"code": "000000"})
    assert response["Location"] == reverse("login")
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_faculty_are_not_asked_under_the_default(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    make_user("faculty1", staff=False, superuser=False)
    sign_in(client, "faculty1")
    assert two_factor.SESSION_KEY not in client.session


@pytest.mark.django_db
def test_everyone_and_off(client, settings):
    make_user("faculty1", staff=False, superuser=False)
    settings.TWO_FACTOR_REQUIRED = "everyone"
    sign_in(client, "faculty1")
    assert client.session.get(two_factor.SESSION_KEY)
    client.logout()
    settings.TWO_FACTOR_REQUIRED = "off"
    make_user()
    sign_in(client)
    assert two_factor.SESSION_KEY not in client.session


@pytest.mark.django_db
def test_someone_who_turned_it_on_is_always_asked(client, settings):
    settings.TWO_FACTOR_REQUIRED = "off"
    enroll(make_user("faculty1", staff=False, superuser=False))
    sign_in(client, "faculty1")
    assert client.session.get(two_factor.SESSION_KEY)


@pytest.mark.django_db
def test_sign_ins_that_skip_the_password_form_are_not_asked(client, settings):
    """Single sign-on and LMS launches log people in without the password form."""
    settings.TWO_FACTOR_REQUIRED = "everyone"
    user = make_user()
    client.force_login(user)
    assert client.get(reverse("admin:index")).status_code == 200


@pytest.mark.django_db
def test_manage_page_and_reset(client, settings):
    settings.TWO_FACTOR_REQUIRED = "off"
    user = make_user("faculty1", staff=False, superuser=False)
    secret, _ = enroll(user)
    client.force_login(user)
    page = client.get(reverse("two_factor_manage"))
    assert b"Turn off" in page.content
    step = two_factor.current_step()
    new = client.post(reverse("two_factor_manage"), {"code": two_factor.code_at(secret, step), "action": "codes"})
    assert b"new recovery codes" in new.content.lower()
    call_command("reset_two_factor", "faculty1")
    assert not TwoFactorDevice.objects.filter(user=user).exists()
    assert AuditEvent.objects.filter(event="auth.two_factor_reset").exists()


@pytest.mark.django_db
def test_admins_cannot_turn_it_off_when_required(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    user = make_user()
    secret, _ = enroll(user)
    client.force_login(user)
    page = client.get(reverse("two_factor_manage"))
    assert b"Turn off" not in page.content
    client.post(
        reverse("two_factor_manage"),
        {"code": two_factor.code_at(secret, two_factor.current_step()), "action": "off"},
    )
    assert TwoFactorDevice.objects.filter(user=user).exists()


@pytest.mark.django_db
def test_next_is_kept_and_checked(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    secret, _ = enroll(make_user())
    sign_in(client)
    code = two_factor.code_at(secret, two_factor.current_step())
    response = client.post(reverse("two_factor_verify") + "?next=https://evil.example/", {"code": code})
    assert response["Location"] == reverse("admin:index")


def test_account_menu_links_to_two_factor(client, django_user_model):
    user = django_user_model.objects.create_user("menu-user", password="pw-for-menu-test-123")
    client.force_login(user)
    page = client.get("/my/")
    assert b"/accounts/two-factor/manage/" in page.content


@pytest.mark.django_db
def test_web_setup_saves_the_secret_and_the_code_works_next_time(client, settings):
    """The whole round trip: enroll through the web pages, sign out, sign in with the same app."""
    settings.TWO_FACTOR_REQUIRED = "admins"
    make_user()
    sign_in(client)
    client.get(reverse("two_factor_setup"))
    secret = client.session["two_factor_new_secret"]
    client.post(reverse("two_factor_setup"), {"code": two_factor.code_at(secret, two_factor.current_step())})
    assert TwoFactorDevice.objects.get(user__username="admin").secret == secret
    client.logout()
    sign_in(client)
    done = client.post(
        reverse("two_factor_verify"), {"code": two_factor.code_at(secret, two_factor.current_step() + 1)}
    )
    assert done.status_code == 302
    assert client.get(reverse("admin:index")).status_code == 200


@pytest.mark.django_db
def test_signing_in_again_does_not_reset_the_code_limit(client, settings):
    """Wrong codes lock the device itself, so a fresh session gives no fresh guesses."""
    settings.TWO_FACTOR_REQUIRED = "admins"
    user = make_user()
    secret, codes = enroll(user)
    sign_in(client)
    for _ in range(two_factor.MAX_FAILURES):
        client.post(reverse("two_factor_verify"), {"code": "000000"})
    assert two_factor.code_locked_seconds(user) > 0
    assert AuditEvent.objects.filter(event="auth.two_factor_locked").exists()
    # A new sign-in, and even the right code or a recovery code, is refused while locked.
    sign_in(client)
    right = client.post(reverse("two_factor_verify"), {"code": two_factor.code_at(secret, two_factor.current_step())})
    assert right.status_code == 200 and b"Too many wrong codes" in right.content
    assert client.post(reverse("two_factor_verify"), {"code": codes[0]}).status_code == 200
    # The password counter is separate: a correct password did not clear the code pause.
    assert login_throttle.locked_seconds(user.get_username()) == 0
    # Once the pause has passed, the right code works and clears the counter.
    from datetime import timedelta

    from django.utils import timezone

    LoginThrottle.objects.filter(key=login_throttle.code_key(user.get_username())).update(
        locked_until=timezone.now() - timedelta(seconds=1)
    )
    done = client.post(reverse("two_factor_verify"), {"code": two_factor.code_at(secret, two_factor.current_step())})
    assert done.status_code == 302
    assert two_factor.code_locked_seconds(user) == 0
    assert not LoginThrottle.objects.filter(key=login_throttle.code_key(user.get_username())).exists()


@pytest.mark.django_db
def test_manage_page_waits_for_the_code(client, settings):
    """Until the code is given, the manage page (set-up date, codes left) stays closed."""
    settings.TWO_FACTOR_REQUIRED = "admins"
    enroll(make_user())
    sign_in(client)
    response = client.get(reverse("two_factor_manage"))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("two_factor_verify"))


@pytest.mark.django_db
def test_unlock_login_frees_the_code_pause_too(client, settings):
    settings.TWO_FACTOR_REQUIRED = "admins"
    user = make_user()
    enroll(user)
    sign_in(client)
    for _ in range(two_factor.MAX_FAILURES):
        client.post(reverse("two_factor_verify"), {"code": "000000"})
    assert two_factor.code_locked_seconds(user) > 0
    call_command("unlock_login", "admin")
    assert two_factor.code_locked_seconds(user) == 0
