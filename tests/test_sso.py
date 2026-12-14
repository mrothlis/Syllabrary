"""Single sign-on: settings, account matching, roles and the sign-in page."""

import os
import subprocess
import sys

import pytest
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.contrib.auth import get_user_model
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.urls import reverse

from config import sso as sso_config
from syllabrary.models import Instructor
from syllabrary.sso import ADMIN_GROUP_NAME, SocialAccountAdapter

OIDC = sso_config.build(
    {
        "SSO_PROTOCOL": "oidc",
        "SSO_OIDC_ISSUER": "https://idp.example.edu/realms/campus",
        "SSO_OIDC_CLIENT_ID": "syllabrary",
        "SSO_OIDC_CLIENT_SECRET": "s3cret",
        "SSO_ALLOW_ANY_DOMAIN": "true",
    }
)
OIDC_SETTINGS = dict(OIDC)


def sso_settings(**extra):
    return override_settings(ROOT_URLCONF="tests.sso_urls", **{**OIDC_SETTINGS, **extra})


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


# --- settings ---------------------------------------------------------------


def test_sso_is_off_by_default():
    out = sso_config.build({})
    assert out["SSO_ENABLED"] is False and out["SOCIALACCOUNT_PROVIDERS"] == {}
    assert out["LOCAL_LOGIN"] == "everyone"


def test_oidc_settings():
    app = OIDC["SOCIALACCOUNT_PROVIDERS"]["openid_connect"]["APPS"][0]
    assert app["provider_id"] == "campus" and app["client_id"] == "syllabrary"
    assert app["settings"]["server_url"] == "https://idp.example.edu/realms/campus"
    assert OIDC["SOCIALACCOUNT_PROVIDERS"]["openid_connect"]["OAUTH_PKCE_ENABLED"] is True


def test_oidc_secret_can_come_from_a_file(tmp_path):
    f = tmp_path / "secret.txt"
    f.write_text("from-file\n")
    out = sso_config.build(
        {
            "SSO_PROTOCOL": "oidc",
            "SSO_OIDC_ISSUER": "https://x",
            "SSO_OIDC_CLIENT_ID": "a",
            "SSO_OIDC_CLIENT_SECRET_FILE": str(f),
            "SSO_ALLOWED_EMAIL_DOMAINS": "example.edu",
        }
    )
    assert out["SOCIALACCOUNT_PROVIDERS"]["openid_connect"]["APPS"][0]["secret"] == "from-file"


def test_saml_settings_with_metadata_url():
    out = sso_config.build(
        {
            "SSO_PROTOCOL": "saml",
            "SSO_SAML_IDP_ENTITY_ID": "https://idp.example.edu/idp/shibboleth",
            "SSO_SAML_IDP_METADATA_URL": "https://idp.example.edu/idp/shibboleth",
            "SSO_ATTR_EMAIL": "mail, urn:oid:0.9.2342.19200300.100.1.3",
            "SSO_ALLOWED_EMAIL_DOMAINS": "example.edu",
        }
    )
    app = out["SOCIALACCOUNT_PROVIDERS"]["saml"]["APPS"][0]
    assert app["client_id"] == "campus" and app["provider_id"] == "https://idp.example.edu/idp/shibboleth"
    assert app["settings"]["idp"]["metadata_url"].startswith("https://")
    assert app["settings"]["attribute_mapping"]["email"] == ["mail", "urn:oid:0.9.2342.19200300.100.1.3"]
    assert app["settings"]["advanced"]["want_assertion_signed"] is True


@pytest.mark.parametrize(
    "env, needs",
    [
        ({"SSO_PROTOCOL": "oidc"}, "SSO_OIDC_ISSUER"),
        ({"SSO_PROTOCOL": "saml"}, "SSO_SAML_IDP_ENTITY_ID"),
        ({"SSO_PROTOCOL": "saml", "SSO_SAML_IDP_ENTITY_ID": "x"}, "SSO_SAML_IDP_METADATA_URL"),
        ({"SSO_PROTOCOL": "cas"}, "SSO_PROTOCOL"),
        ({"LOCAL_LOGIN": "admins-only"}, "SSO_PROTOCOL"),
    ],
)
def test_incomplete_settings_explain_what_is_missing(env, needs):
    with pytest.raises(RuntimeError, match=needs):
        sso_config.build(env)


def test_sso_refuses_to_start_without_allowed_domains():
    from django.core.exceptions import ImproperlyConfigured

    env = {
        "SSO_PROTOCOL": "oidc",
        "SSO_OIDC_ISSUER": "https://idp.example.edu",
        "SSO_OIDC_CLIENT_ID": "a",
        "SSO_OIDC_CLIENT_SECRET": "b",
    }
    with pytest.raises(ImproperlyConfigured, match="SSO_ALLOWED_EMAIL_DOMAINS"):
        sso_config.build(env)
    assert sso_config.build({**env, "SSO_ALLOW_ANY_DOMAIN": "true"})["SSO_ALLOWED_EMAIL_DOMAINS"] == []
    assert sso_config.build({**env, "SSO_ALLOWED_EMAIL_DOMAINS": "@Example.edu"})["SSO_ALLOWED_EMAIL_DOMAINS"] == [
        "example.edu"
    ]


def test_email_is_not_a_default_saml_id():
    uid = sso_config.DEFAULT_ATTRIBUTES["uid"]
    assert "email" not in uid and "mail" not in uid and "urn:oid:0.9.2342.19200300.100.1.3" not in uid
    assert "sub" in uid and "oid" in uid


def test_settings_module_loads_with_saml_turned_on():
    env = {
        **os.environ,
        "DJANGO_DEBUG": "true",
        "SSO_PROTOCOL": "saml",
        "SSO_SAML_IDP_ENTITY_ID": "https://idp.example.edu",
        "SSO_SAML_IDP_SSO_URL": "https://idp.example.edu/sso",
        "SSO_SAML_IDP_CERT": "MIIB",
        "SSO_ALLOWED_EMAIL_DOMAINS": "example.edu",
        "DJANGO_SETTINGS_MODULE": "config.settings",
    }
    code = "import django; django.setup(); from django.urls import reverse; print(reverse('saml_acs', args=['campus']))"
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "/sso/saml/campus/acs/"


# --- matching people to accounts --------------------------------------------


def _request():
    request = RequestFactory().get("/sso/oidc/campus/login/callback/")
    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    from django.contrib.auth.models import AnonymousUser

    request.user = AnonymousUser()
    return request


def _login(claims, uid="abc-123"):
    user = get_user_model()(email=claims.get("email", ""))
    account = SocialAccount(provider="campus", uid=uid, extra_data={"id_token": claims, "userinfo": {}})
    sociallogin = SocialLogin(account=account, user=user)
    sociallogin.lookup()
    return sociallogin


def _sign_in(claims, uid="abc-123"):
    sociallogin = _login(claims, uid)
    SocialAccountAdapter().pre_social_login(_request(), sociallogin)
    return sociallogin


@pytest.mark.django_db
@sso_settings()
def test_instructor_matched_by_email_gets_a_login():
    inst = Instructor.objects.create(external_id="900111", name="Pat Lee", email="Pat.Lee@example.edu")
    login = _sign_in({"email": "pat.lee@example.edu", "given_name": "Pat", "family_name": "Lee"})
    inst.refresh_from_db()
    assert inst.user == login.user and login.user.email == "pat.lee@example.edu"
    assert not login.user.has_usable_password()
    # The next sign-in finds the same account through the linked identity.
    again = _sign_in({"email": "pat.lee@example.edu"})
    assert again.is_existing and again.user == login.user
    assert get_user_model().objects.count() == 1


@pytest.mark.django_db
@sso_settings(SSO_ATTRIBUTES={**OIDC["SSO_ATTRIBUTES"], "employee_id": ["banner_id"]})
def test_instructor_matched_by_employee_id_when_email_differs():
    inst = Instructor.objects.create(external_id="900222", name="Sam Roe", email="")
    login = _sign_in({"email": "sroe@example.edu", "banner_id": "900222"})
    inst.refresh_from_db()
    assert inst.user == login.user


@pytest.mark.django_db
@sso_settings()
def test_existing_local_account_is_reused_by_email(django_user_model):
    chair = django_user_model.objects.create_user("chair", "chair@example.edu", "Pw-123456789")
    login = _sign_in({"email": "CHAIR@example.edu"})
    assert login.user == chair


@pytest.mark.django_db
@sso_settings()
def test_superuser_is_not_linked_unless_allowed(django_user_model):
    django_user_model.objects.create_superuser("boss", "boss@example.edu", "Pw-123456789")
    with pytest.raises(ImmediateHttpResponse) as exc:
        _sign_in({"email": "boss@example.edu"})
    assert exc.value.response.status_code == 403
    with override_settings(SSO_LINK_SUPERUSERS=True):
        assert _sign_in({"email": "boss@example.edu"}).user.username == "boss"


@pytest.mark.django_db
@sso_settings()
def test_staff_accounts_are_not_linked_by_email(django_user_model, caplog):
    staff = django_user_model.objects.create_user("chair", "chair@example.edu", "Pw-123456789", is_staff=True)
    with pytest.raises(ImmediateHttpResponse) as exc:
        _sign_in({"email": "chair@example.edu"}, uid="chair-sub")
    html = exc.value.response.content.decode()
    assert exc.value.response.status_code == 403 and "administrator account" in html and "by hand" in html
    assert "did not connect to administrator account" in caplog.text and "chair-sub" in caplog.text
    assert not SocialAccount.objects.exists()
    # Also through the instructor record with that email.
    Instructor.objects.create(external_id="900333", name="Chair Person", email="chair@example.edu", user=staff)
    with pytest.raises(ImmediateHttpResponse):
        _sign_in({"email": "chair@example.edu"}, uid="chair-sub")
    with override_settings(SSO_LINK_STAFF_BY_EMAIL=True):
        assert _sign_in({"email": "chair@example.edu"}, uid="chair-sub").user == staff
    # Once linked (by hand or with the setting), later sign-ins work without it.
    assert _sign_in({"email": "chair@example.edu"}, uid="chair-sub").user == staff


@pytest.mark.django_db
@sso_settings(SSO_LINK_STAFF_BY_EMAIL=True)
def test_superusers_need_their_own_setting(django_user_model):
    django_user_model.objects.create_superuser("boss", "boss@example.edu", "Pw-123456789")
    with pytest.raises(ImmediateHttpResponse):
        _sign_in({"email": "boss@example.edu"})


@pytest.mark.django_db
@sso_settings()
def test_unverified_oidc_email_is_refused(django_user_model):
    pat = django_user_model.objects.create_user("pat", "pat@example.edu")
    with pytest.raises(ImmediateHttpResponse) as exc:
        _sign_in({"email": "pat@example.edu", "email_verified": False})
    assert "verified" in exc.value.response.content.decode()
    with pytest.raises(ImmediateHttpResponse):
        _sign_in({"email": "pat@example.edu", "email_verified": "false"})
    assert _sign_in({"email": "pat@example.edu", "email_verified": True}).user == pat


@pytest.mark.django_db
@sso_settings(SSO_OIDC_REQUIRE_EMAIL_VERIFIED=True)
def test_email_verified_can_be_required():
    with pytest.raises(ImmediateHttpResponse):
        _sign_in({"email": "new@example.edu"})
    assert _sign_in({"email": "new@example.edu", "email_verified": "true"}).user.pk


@pytest.mark.django_db
@sso_settings()
def test_old_email_links_move_to_the_stable_id(django_user_model):
    """A sign-in linked by email (the old default ID) keeps its account when the stable ID arrives."""
    pat = django_user_model.objects.create_user("pat", "pat@example.edu")
    SocialAccount.objects.create(provider="campus", uid="Pat@example.edu", user=pat)
    login = _sign_in({"email": "pat@example.edu"}, uid="name-id-123")
    assert login.is_existing and login.user == pat
    assert list(SocialAccount.objects.values_list("uid", flat=True)) == ["name-id-123"]
    from syllabrary.models import AuditEvent

    assert AuditEvent.objects.filter(event="auth.sso_link_updated").exists()


@pytest.mark.django_db
@sso_settings(SSO_AUTO_CREATE_USERS=False)
def test_unknown_person_refused_when_auto_create_off():
    with pytest.raises(ImmediateHttpResponse) as exc:
        _sign_in({"email": "visitor@example.edu"})
    assert "No Syllabrary account" in exc.value.response.content.decode()
    assert get_user_model().objects.count() == 0
    # The refusal is in the audit trail even though the sign-in's own changes were undone.
    from syllabrary.models import AuditEvent

    refused = AuditEvent.objects.get(event="auth.sso_refused")
    assert refused.details["email"] == "visitor@example.edu" and "No Syllabrary account" in refused.details["reason"]


@pytest.mark.django_db
@sso_settings()
def test_unknown_person_gets_an_account_when_auto_create_on():
    login = _sign_in({"email": "new.hire@example.edu", "name": "New Hire"})
    assert login.user.username == "new.hire" and login.user.first_name == "New" and login.user.last_name == "Hire"
    assert not login.user.is_staff


@pytest.mark.django_db
@sso_settings(SSO_ALLOWED_EMAIL_DOMAINS=["example.edu"])
def test_other_email_domains_are_refused():
    assert _sign_in({"email": "a@mail.example.edu"}).user.pk
    with pytest.raises(ImmediateHttpResponse):
        _sign_in({"email": "someone@gmail.com"}, uid="other")
    with pytest.raises(ImmediateHttpResponse):
        _sign_in({"email": "x@notexample.edu"}, uid="other2")


@pytest.mark.django_db
@sso_settings()
def test_missing_email_is_explained():
    with pytest.raises(ImmediateHttpResponse) as exc:
        _sign_in({"name": "No Mail"})
    assert "email" in exc.value.response.content.decode()


@pytest.mark.django_db
@sso_settings(SSO_ALLOWED_GROUPS=["faculty", "staff"])
def test_allowed_groups():
    assert _sign_in({"email": "f@example.edu", "groups": ["Faculty"]}).user.pk
    with pytest.raises(ImmediateHttpResponse):
        _sign_in({"email": "s@example.edu", "groups": ["student"]}, uid="stu")


@pytest.mark.django_db
@sso_settings(SSO_ADMIN_GROUPS=["syllabrary-admins"])
def test_admin_role_follows_the_campus_group():
    login = _sign_in({"email": "ad@example.edu", "groups": ["staff", "syllabrary-admins"]})
    user = get_user_model().objects.get(pk=login.user.pk)
    assert user.is_staff and user.groups.filter(name=ADMIN_GROUP_NAME).exists()
    assert user.has_perm("syllabrary.change_syllabus") and not user.has_perm("auth.change_user")
    _sign_in({"email": "ad@example.edu", "groups": ["staff"]})
    user = get_user_model().objects.get(pk=login.user.pk)
    assert not user.is_staff and not user.groups.exists()


@pytest.mark.django_db
@sso_settings(SSO_ADMIN_GROUPS=["syllabrary-admins"], SSO_LINK_SUPERUSERS=True)
def test_superusers_keep_their_rights(django_user_model):
    boss = django_user_model.objects.create_superuser("boss", "boss@example.edu", "Pw-123456789")
    _sign_in({"email": "boss@example.edu", "groups": []})
    boss.refresh_from_db()
    assert boss.is_staff and boss.is_superuser


@pytest.mark.django_db
@sso_settings()
def test_saml_attributes_are_read():
    user = get_user_model()(email="")
    attrs = {
        "urn:oid:0.9.2342.19200300.100.1.3": ["kim@example.edu"],
        "urn:oid:2.5.4.42": ["Kim"],
        "urn:oid:2.5.4.4": ["Doe"],
        "urn:oid:1.3.6.1.4.1.5923.1.1.1.1": ["faculty", "member"],
    }
    account = SocialAccount(provider="https://idp.example.edu/idp/shibboleth", uid="kim@example.edu", extra_data=attrs)
    from syllabrary.sso import identity_from

    ident = identity_from(SocialLogin(account=account, user=user))
    assert (ident.email, ident.first_name, ident.last_name) == ("kim@example.edu", "Kim", "Doe")
    assert ident.group_set() == {"faculty", "member"}


# --- sign-in page and local passwords ---------------------------------------


@pytest.mark.django_db
def test_sign_in_page_without_sso(client):
    html = client.get(reverse("login")).content.decode()
    assert "institutional account" not in html and 'name="password"' in html


@pytest.mark.django_db
@sso_settings()
def test_sign_in_page_shows_the_campus_button(client):
    html = client.get(reverse("login") + "?next=/my/").content.decode()
    assert 'action="/sso/oidc/campus/login/"' in html and "Sign in with your institutional account" in html
    assert 'name="next" value="/my/"' in html
    assert "Sign in with a username and password" in html


@pytest.mark.django_db
@sso_settings()
def test_campus_button_starts_the_oidc_redirect(client, monkeypatch):
    from allauth.socialaccount.providers.openid_connect.views import OpenIDConnectOAuth2Adapter

    monkeypatch.setattr(
        OpenIDConnectOAuth2Adapter,
        "openid_config",
        property(
            lambda self: {
                "authorization_endpoint": "https://idp.example.edu/auth",
                "token_endpoint": "https://idp.example.edu/token",
                "userinfo_endpoint": "https://idp.example.edu/userinfo",
                "issuer": "https://idp.example.edu/realms/campus",
                "jwks_uri": "https://idp.example.edu/certs",
            }
        ),
    )
    resp = client.post("/sso/oidc/campus/login/", {"process": "login"})
    assert resp.status_code == 302 and resp["Location"].startswith("https://idp.example.edu/auth?")
    assert (
        "code_challenge=" in resp["Location"]
        and "redirect_uri=http%3A%2F%2Ftestserver%2Fsso%2Foidc%2Fcampus%2Flogin%2Fcallback%2F" in resp["Location"]
    )


@pytest.mark.django_db
@sso_settings()
def test_allauth_account_pages_send_people_to_sign_in(client):
    for url in ["/sso/login/", "/sso/signup/", "/sso/password/reset/", "/sso/3rdparty/"]:
        resp = client.get(url)
        assert resp.status_code == 302 and resp["Location"].startswith(reverse("login")), url


@pytest.mark.django_db
@sso_settings(LOCAL_LOGIN="admins-only")
def test_admins_only_local_login(client, django_user_model):
    django_user_model.objects.create_user("pat", password="Right-pass-123")
    django_user_model.objects.create_superuser("boss", "", "Right-pass-123")
    page = client.get(reverse("login")).content.decode()
    assert "only for site administrators" in page and "Administrator sign in" in page
    resp = client.post(reverse("login"), {"username": "pat", "password": "Right-pass-123"})
    assert resp.status_code == 200 and "Check your username and password" in resp.content.decode()
    assert client.post(reverse("login"), {"username": "boss", "password": "Right-pass-123"}).status_code == 302
