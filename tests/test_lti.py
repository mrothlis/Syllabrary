"""LTI 1.3 launch, mapping and Deep Linking, against a simulated LMS platform."""

import json
import time
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import reverse
from jwt.algorithms import RSAAlgorithm

from integrations.lms import lti13
from integrations.lms.base import LaunchContext, PatternMappingRule, SectionKey, parse_section_param
from integrations.models import LTIContextLink, LTIPlatform, LTIState, LTIUser
from integrations.sis.csv_adapter import CSVAdapter
from syllabrary.models import Instructor, Section, Syllabus, SyllabusTemplate
from syllabrary.sync import sync
from tests.test_sis import SAMPLE

ISS = "https://lms.example.edu"
CLIENT = "client-123"
DEPLOYMENT = "deploy-1"
C = "https://purl.imsglobal.org/spec/lti/claim/"
DL = "https://purl.imsglobal.org/spec/lti-dl/claim/"
LEARNER = "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"
INSTRUCTOR = "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"


class FakePlatform:
    """Enough of an LMS to run real launches: it signs id_tokens with its own key."""

    def __init__(self, record: LTIPlatform):
        self.record = record
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "platform-key-1"
        self.pem = self.key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )

    def jwks(self):
        jwk = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update({"kid": self.kid, "alg": "RS256", "use": "sig"})
        return {"keys": [jwk]}

    def login(self, client, **extra):
        resp = client.post(
            reverse("lti:login"),
            {
                "iss": ISS,
                "client_id": CLIENT,
                "login_hint": "hint-1",
                "lti_message_hint": "msg-1",
                "target_link_uri": "http://testserver/lti/launch/",
                "lti_deployment_id": DEPLOYMENT,
                **extra,
            },
        )
        return resp

    def id_token(
        self,
        nonce,
        *,
        roles=(LEARNER,),
        message_type="LtiResourceLinkRequest",
        sub="user-1",
        email="",
        context=None,
        custom=None,
        lis=None,
        key=None,
        **overrides,
    ):
        now = int(time.time())
        claims = {
            "iss": ISS,
            "aud": CLIENT,
            "sub": sub,
            "iat": now,
            "exp": now + 300,
            "nonce": nonce,
            C + "version": "1.3.0",
            C + "message_type": message_type,
            C + "deployment_id": DEPLOYMENT,
            C + "roles": list(roles),
            C + "context": context
            if context is not None
            else {"id": "ctx-1", "label": "ENGL1101", "title": "English Comp"},
        }
        if message_type == "LtiResourceLinkRequest":
            claims[C + "resource_link"] = {"id": "rl-1"}
        else:
            claims[DL + "deep_linking_settings"] = {
                "deep_link_return_url": ISS + "/dl/return",
                "accept_types": ["ltiResourceLink"],
                "data": "opaque",
            }
        if email:
            claims["email"] = email
        if custom:
            claims[C + "custom"] = custom
        if lis:
            claims[C + "lis"] = lis
        claims.update(overrides)
        return jwt.encode(claims, key or self.pem, algorithm="RS256", headers={"kid": self.kid})

    def launch(self, client, **kwargs):
        resp = self.login(client)
        assert resp.status_code == 302, resp.content
        params = parse_qs(urlsplit(resp.url).query)
        state, nonce = params["state"][0], params["nonce"][0]
        return client.post(reverse("lti:launch"), {"id_token": self.id_token(nonce, **kwargs), "state": state})


@pytest.fixture
def schedule(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")


@pytest.fixture
def platform(db, monkeypatch):
    cache.clear()
    record = LTIPlatform.objects.create(
        name="Test LMS",
        issuer=ISS,
        client_id=CLIENT,
        deployment_ids=DEPLOYMENT,
        auth_login_url=ISS + "/oidc/auth",
        key_set_url=ISS + "/jwks",
    )
    fake = FakePlatform(record)
    monkeypatch.setattr(lti13, "_fetch_jwks", lambda url: fake.jwks())
    return fake


def _trust_email(platform):
    platform.record.trust_email_for_linking = True
    platform.record.save()


def _publish(crns, owner_email="alex.example@example.edu", content=None):
    inst = Instructor.objects.get(email=owner_email)
    from syllabrary.accounts import create_login

    create_login(inst)
    inst.refresh_from_db()
    sections = [Section.objects.get(crn=c) for c in crns]
    s = Syllabus.objects.create(
        course=sections[0].course,
        term=sections[0].term,
        template=SyllabusTemplate.default(),
        owner=inst.user,
        content=content or {"description": "Welcome to the course syllabus text."},
    )
    s.sections.set(sections)
    s.publish()
    return s


# --- Unit: mapping ------------------------------------------------------------------


def test_pattern_rule_finds_every_section():
    ctx = LaunchContext(issuer=ISS, deployment_id="d", context_id="c", context_label="202702_20001 / 202702_20002")
    rule = PatternMappingRule("context_label", r"(?P<term>\d{6})_(?P<crn>\d{5})")
    assert rule.sections_for(ctx) == [SectionKey("202702", "20001"), SectionKey("202702", "20002")]
    custom = LaunchContext(issuer=ISS, deployment_id="d", context_id="c", custom={"section": "202702.20010"})
    assert PatternMappingRule("custom:section", r"(?P<term>\d+)\.(?P<crn>\d+)").sections_for(custom) == [
        SectionKey("202702", "20010")
    ]
    assert PatternMappingRule("", r"(?P<term>x)(?P<crn>y)").sections_for(ctx) == []


def test_parse_section_param():
    assert parse_section_param("202702:20001, 202702:20002,bad") == [
        SectionKey("202702", "20001"),
        SectionKey("202702", "20002"),
    ]


# --- Login and launch validation -----------------------------------------------------


def test_login_redirects_to_platform_with_state_and_nonce(client, platform):
    resp = platform.login(client)
    assert resp.status_code == 302
    url = urlsplit(resp.url)
    assert f"{url.scheme}://{url.netloc}{url.path}" == ISS + "/oidc/auth"
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["client_id"] == CLIENT and q["login_hint"] == "hint-1" and q["lti_message_hint"] == "msg-1"
    assert q["redirect_uri"] == "http://testserver/lti/launch/"
    assert q["response_mode"] == "form_post" and q["scope"] == "openid" and q["prompt"] == "none"
    assert LTIState.objects.get(state=q["state"]).nonce == q["nonce"]


def test_login_refuses_unknown_issuer_and_deployment(client, platform):
    assert platform.login(client, iss="https://other.example.edu").status_code == 400
    assert platform.login(client, lti_deployment_id="someone-else").status_code == 400


def test_student_launch_shows_published_syllabus_in_frame(client, schedule, platform):
    _publish(["20001"])
    platform.record.mapping_source = "custom:section"
    platform.record.save()
    resp = platform.launch(client, custom={"section": "202702_20001"})
    html = resp.content.decode()
    assert resp.status_code == 200
    assert "Welcome to the course syllabus text." in html
    assert "For instructors" not in html
    assert "X-Frame-Options" not in resp.headers
    assert f"frame-ancestors 'self' {ISS}" in resp.headers["Content-Security-Policy"]
    assert "script-src 'self'" in resp.headers["Content-Security-Policy"]
    assert '<base target="_blank">' in html
    # The admin sees which identifiers the launch carried, without personal details.
    platform.record.refresh_from_db()
    assert platform.record.last_launch["custom"] == {"section": "202702_20001"}
    assert "sub" not in platform.record.last_launch and "email" not in json.dumps(platform.record.last_launch)


def test_launch_cannot_be_replayed(client, schedule, platform):
    resp = platform.login(client)
    q = parse_qs(urlsplit(resp.url).query)
    token = platform.id_token(q["nonce"][0])
    data = {"id_token": token, "state": q["state"][0]}
    assert client.post(reverse("lti:launch"), data).status_code == 200
    again = client.post(reverse("lti:launch"), data)
    assert again.status_code == 400 and "expired or was already used" in again.content.decode()


@pytest.mark.parametrize(
    "change, message",
    [
        ({"aud": "someone-else"}, "refused"),
        ({"iss": "https://evil.example.com"}, "refused"),
        ({"exp": int(time.time()) - 3600}, "refused"),
        ({C + "version": "1.1"}, "Only LTI 1.3"),
        ({C + "deployment_id": "unknown"}, "deployment is not registered"),
        ({C + "message_type": "LtiSubmissionReviewRequest"}, "does not handle"),
    ],
)
def test_launch_rejects_bad_tokens(client, schedule, platform, change, message):
    resp = platform.launch(client, **change)
    assert resp.status_code == 400
    assert message in resp.content.decode()


def test_launch_rejects_wrong_nonce_and_foreign_key(client, schedule, platform):
    resp = platform.login(client)
    q = parse_qs(urlsplit(resp.url).query)
    bad = client.post(reverse("lti:launch"), {"id_token": platform.id_token("not-the-nonce"), "state": q["state"][0]})
    assert bad.status_code == 400 and "nonce" in bad.content.decode()

    other = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    resp = platform.login(client)
    q = parse_qs(urlsplit(resp.url).query)
    forged = client.post(
        reverse("lti:launch"), {"id_token": platform.id_token(q["nonce"][0], key=other), "state": q["state"][0]}
    )
    assert forged.status_code == 400 and "refused" in forged.content.decode()


def test_state_cookie_must_match_when_present(client, schedule, platform):
    resp = platform.login(client)
    q = parse_qs(urlsplit(resp.url).query)
    client.cookies["syllabrary_lti_state"] = "something-else"
    bad = client.post(reverse("lti:launch"), {"id_token": platform.id_token(q["nonce"][0]), "state": q["state"][0]})
    assert bad.status_code == 400 and "does not match this browser" in bad.content.decode()


# --- Instructors ---------------------------------------------------------------------


def test_unlinked_course_student_sees_message(client, schedule, platform):
    resp = platform.launch(client)
    html = resp.content.decode()
    assert resp.status_code == 200 and "not linked to a syllabus yet" in html


def test_instructor_links_course_then_students_see_syllabus(client, schedule, platform):
    _publish(["20001"])
    _trust_email(platform)
    resp = platform.launch(client, roles=[INSTRUCTOR], email="Alex.Example@example.edu", sub="alex-sub")
    html = resp.content.decode()
    assert "Link this course to your sections" in html
    assert "MATH" not in html  # only their own sections are offered
    user = Instructor.objects.get(email="alex.example@example.edu").user
    assert LTIUser.objects.get(sub="alex-sub").user == user

    token = resp.context["token"]
    sec = Section.objects.get(crn="20001")
    linked = client.post(reverse("lti:link_course"), {"token": token, "sections": [sec.pk]})
    assert "Welcome to the course syllabus text." in linked.content.decode()
    assert list(LTIContextLink.objects.get(context_id="ctx-1").sections.all()) == [sec]

    # Each form token works once.
    again = client.post(reverse("lti:link_course"), {"token": token, "sections": [sec.pk]})
    assert again.status_code == 400 and "already sent" in again.content.decode()

    # A section the instructor does not teach is ignored.
    other = Section.objects.get(crn="20010")
    resp2 = client.post(reverse("lti:link_course"), {"token": linked.context["token"], "sections": [other.pk]})
    assert "Choose at least one section" in resp2.content.decode()

    student = platform.launch(client, sub="student-1")
    assert "Welcome to the course syllabus text." in student.content.decode()


def test_instructor_gets_single_use_editor_link(client, schedule, platform):
    s = _publish(["20001"])
    _trust_email(platform)
    platform.record.mapping_source = "context_label"
    platform.record.mapping_pattern = r"(?P<term>\d{6})-(?P<crn>\d{5})"
    platform.record.save()
    resp = platform.launch(
        client,
        roles=[INSTRUCTOR],
        email="alex.example@example.edu",
        context={"id": "ctx-9", "label": "202702-20001", "title": "ENGL 1101"},
    )
    editor_url = resp.context["editor_url"]
    assert "Edit your syllabus" in resp.content.decode()
    path = urlsplit(editor_url).path
    # Opening the link only asks; it signs nobody in (link checkers and previews fetch links).
    page = client.get(path)
    assert page.status_code == 200 and "Continue as" in page.content.decode()
    assert client.get(reverse("syllabrary:my_syllabi")).status_code == 302
    # The button is a form with a CSRF token.
    csrf_client = Client(enforce_csrf_checks=True)
    assert csrf_client.post(path).status_code == 403
    go = client.post(path)
    assert go.status_code == 302 and go.url == reverse("syllabrary:edit_step", args=[s.uuid, 1])
    assert client.get(go.url).status_code == 200  # now signed in
    client.logout()
    assert client.get(path).status_code == 410  # single use
    assert client.post(path).status_code == 410


def test_staff_accounts_are_never_matched_by_email(client, schedule, platform, django_user_model):
    _trust_email(platform)
    django_user_model.objects.create_user("boss", email="boss@example.edu", is_staff=True)
    resp = platform.launch(client, roles=[INSTRUCTOR], email="boss@example.edu", sub="boss-sub")
    assert "could not match your LMS account" not in resp.content.decode()
    assert "Sign in to connect your account" in resp.content.decode()
    assert not LTIUser.objects.exists()


INSTITUTION_INSTRUCTOR = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Instructor"


def test_institution_roles_do_not_make_a_student_a_teacher(client, schedule, platform):
    """Someone who teaches elsewhere but is a student in this course gets the student page."""
    resp = platform.launch(
        client,
        roles=[LEARNER, INSTITUTION_INSTRUCTOR],
        email="alex.example@example.edu",
        context={"id": "ctx-student", "label": "x", "title": "Course"},
    )
    assert resp.status_code == 200
    assert "editor_url" not in resp.context and "token" not in resp.context
    assert not LTIUser.objects.exists()
    dl = platform.launch(
        client,
        message_type="LtiDeepLinkingRequest",
        roles=[LEARNER, INSTITUTION_INSTRUCTOR],
        email="alex.example@example.edu",
    )
    assert dl.status_code == 403


def test_unmatched_instructor_gets_no_editor(client, schedule, platform):
    _trust_email(platform)
    resp = platform.launch(client, roles=[INSTRUCTOR], email="stranger@example.edu")
    assert "Sign in to connect your account" in resp.content.decode()
    assert "editor_url" not in resp.context


# --- Deep Linking --------------------------------------------------------------------


def test_deep_linking_returns_signed_link_that_launches(client, schedule, platform):
    _publish(["20001", "20002"])
    _trust_email(platform)
    resp = platform.launch(
        client, message_type="LtiDeepLinkingRequest", roles=[INSTRUCTOR], email="alex.example@example.edu"
    )
    assert resp.status_code == 200 and "Add a syllabus link" in resp.content.decode()
    picks = [Section.objects.get(crn=c).pk for c in ("20001", "20002")]
    back = client.post(reverse("lti:deep_link"), {"token": resp.context["token"], "sections": picks})
    html = back.content.decode()
    assert f'action="{ISS}/dl/return"' in html

    # The LMS verifies the response with the tool's published key.
    jwks = client.get(reverse("lti:jwks")).json()
    token = back.context["jwt"]
    kid = jwt.get_unverified_header(token)["kid"]
    key = jwt.PyJWK(next(k for k in jwks["keys"] if k["kid"] == kid)).key
    claims = jwt.decode(token, key, algorithms=["RS256"], audience=ISS, issuer=CLIENT)
    assert claims[C + "message_type"] == "LtiDeepLinkingResponse"
    assert claims[C + "deployment_id"] == DEPLOYMENT and claims[DL + "data"] == "opaque"
    item = claims[DL + "content_items"][0]
    assert item["type"] == "ltiResourceLink" and item["url"] == "http://testserver/lti/launch/"
    assert item["custom"] == {"syllabrary_section": "202702:20001,202702:20002"}

    # Launching that link in another course finds the sections from its custom parameter.
    student = platform.launch(client, custom=item["custom"], context={"id": "other-course"})
    assert "Welcome to the course syllabus text." in student.content.decode()


def test_students_cannot_deep_link(client, schedule, platform):
    resp = platform.launch(client, message_type="LtiDeepLinkingRequest")
    assert resp.status_code == 403


def test_jwks_is_published_and_stable(client, db):
    first = client.get(reverse("lti:jwks")).json()
    assert len(first["keys"]) == 1 and first["keys"][0]["alg"] == "RS256" and "d" not in first["keys"][0]
    assert client.get(reverse("lti:jwks")).json() == first


def test_setup_page_is_staff_only(client, django_user_model):
    assert client.get(reverse("lti:setup")).status_code == 302
    client.force_login(django_user_model.objects.create_user("admin", is_staff=True))
    html = client.get(reverse("lti:setup")).content.decode()
    assert "http://testserver/lti/login/" in html and "http://testserver/lti/jwks.json" in html


# --- Linking an LMS account to a Syllabrary login -----------------------------------

TA = "http://purl.imsglobal.org/vocab/lis/v2/membership/Instructor#TeachingAssistant"


def test_email_alone_does_not_link_by_default(client, schedule, platform):
    """Without trust_email_for_linking, an instructor signs in once to link their LMS account."""
    _publish(["20001"])
    resp = platform.launch(client, roles=[INSTRUCTOR], email="alex.example@example.edu", sub="alex-sub")
    assert resp.context["matched_user"] is None and "editor_url" not in resp.context
    assert not LTIUser.objects.exists()
    link = urlsplit(resp.context["link_account_url"]).path

    # Not signed in yet: the normal sign-in page (campus sign-in or a password), then back here.
    go = client.get(link)
    assert go.status_code == 302 and go.url.startswith(reverse("login")) and "next=" in go.url

    alex = Instructor.objects.get(email="alex.example@example.edu").user
    client.force_login(alex)
    page = client.get(link)
    assert page.status_code == 200 and "Connect my accounts" in page.content.decode()
    assert not LTIUser.objects.exists()  # looking does not link
    assert Client(enforce_csrf_checks=True).post(link).status_code in (302, 403)
    done = client.post(link)
    assert "is connected" in done.content.decode()
    assert LTIUser.objects.get(sub="alex-sub").user == alex
    from syllabrary.models import AuditEvent

    assert AuditEvent.objects.filter(event="lti.account_linked", username=alex.username).exists()
    # Used up: the account is linked now.
    assert client.get(link).status_code == 410

    client.logout()
    again = platform.launch(client, roles=[INSTRUCTOR], email="alex.example@example.edu", sub="alex-sub")
    assert again.context["matched_user"] == alex and again.context["editor_url"]


def test_link_page_refuses_admins_and_other_emails(client, schedule, platform, django_user_model):
    resp = platform.launch(client, roles=[INSTRUCTOR], email="pat@example.edu", sub="pat-sub")
    link = urlsplit(resp.context["link_account_url"]).path
    client.force_login(django_user_model.objects.create_user("admin", email="pat@example.edu", is_staff=True))
    assert client.get(link).status_code == 403 and client.post(link).status_code == 403
    client.force_login(django_user_model.objects.create_user("other", email="someone.else@example.edu"))
    page = client.get(link)
    assert page.status_code == 403 and "different email addresses" in page.content.decode()
    assert not LTIUser.objects.exists()
    # A token that was changed or has expired is refused.
    assert client.get(reverse("lti:link_account", args=["not-a-token"])).status_code == 410


def test_teaching_assistants_are_not_linked_by_email(client, schedule, platform):
    _trust_email(platform)
    resp = platform.launch(client, roles=[TA], email="alex.example@example.edu", sub="ta-sub")
    assert resp.context["teacher"] and resp.context["matched_user"] is None
    assert resp.context["link_account_url"] and not LTIUser.objects.exists()


def test_inactive_accounts_are_not_linked_by_email(client, schedule, platform, django_user_model):
    _trust_email(platform)
    django_user_model.objects.create_user("gone", email="gone@example.edu", is_active=False)
    resp = platform.launch(client, roles=[INSTRUCTOR], email="gone@example.edu", sub="gone-sub")
    assert resp.context["matched_user"] is None and not LTIUser.objects.exists()


def test_deep_link_token_works_once(client, schedule, platform):
    _publish(["20001"])
    _trust_email(platform)
    resp = platform.launch(
        client, message_type="LtiDeepLinkingRequest", roles=[INSTRUCTOR], email="alex.example@example.edu"
    )
    pick = [Section.objects.get(crn="20001").pk]
    assert client.post(reverse("lti:deep_link"), {"token": resp.context["token"], "sections": pick}).status_code == 200
    again = client.post(reverse("lti:deep_link"), {"token": resp.context["token"], "sections": pick})
    assert again.status_code == 400


def test_page_tokens_expire_after_15_minutes(client, schedule, platform, monkeypatch):
    from integrations.lms import views

    token, unused = views._sign({"action": "link"}), views._sign({"action": "link"})
    assert views._unsign(token)["action"] == "link"
    later = time.time() + 16 * 60
    monkeypatch.setattr("django.core.signing.time.time", lambda: later)
    with pytest.raises(lti13.LTIError, match="expired"):
        views._unsign(unused)


# --- Student privacy in the audit trail ------------------------------------------------


def test_student_launches_keep_no_network_address(client, schedule, platform):
    from syllabrary.models import AuditEvent

    platform.launch(client, sub="student-1", REMOTE_ADDR="10.9.8.7")
    student = AuditEvent.objects.get(event="lti.launch")
    assert student.ip == "" and student.details["role"] == "student" and student.username == ""
    assert "student-1" not in json.dumps(student.details)

    platform.launch(client, **{"exp": int(time.time()) - 3600})
    refused = AuditEvent.objects.get(event="lti.launch_refused")
    assert refused.ip == ""

    platform.launch(client, roles=[INSTRUCTOR], sub="teacher-1")
    teacher = AuditEvent.objects.filter(event="lti.launch").latest("id")
    assert teacher.details["role"] == "instructor" and teacher.ip == "127.0.0.1"


# --- Platform keys and the tool's own keys ----------------------------------------------


@override_settings(DEBUG=False)
def test_platform_key_set_must_be_https():
    with pytest.raises(ValueError, match="https"):
        lti13._fetch_jwks("http://lms.example.edu/jwks")
    with pytest.raises(ValueError):
        lti13._fetch_jwks("file:///etc/passwd")


def test_platform_key_set_size_is_capped(monkeypatch):
    class Big:
        def __init__(self, body):
            self.body = body

        def read(self, n):
            return self.body[:n]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(lti13.urllib.request, "urlopen", lambda req, timeout: Big(b" " * (2 * 1024 * 1024)))
    with pytest.raises(ValueError, match="1 MB"):
        lti13._fetch_jwks("https://lms.example.edu/jwks")
    monkeypatch.setattr(lti13.urllib.request, "urlopen", lambda req, timeout: Big(b'{"keys": []}'))
    assert lti13._fetch_jwks("https://lms.example.edu/jwks") == {"keys": []}


def test_retired_keys_leave_the_key_set(client, db):
    from datetime import timedelta

    from django.utils import timezone

    from integrations.lms.keys import create_key
    from integrations.models import LTIKey

    old = create_key()
    middle = create_key()
    LTIKey.objects.filter(pk=middle.pk).update(created=timezone.now() - timedelta(days=40))
    LTIKey.objects.filter(pk=old.pk).update(created=timezone.now() - timedelta(days=60))
    recent = create_key()  # replaced "middle" just now
    assert len(client.get(reverse("lti:jwks")).json()["keys"]) == 3

    call_command("retire_lti_keys", "--days", "30")
    kids = {k["kid"] for k in client.get(reverse("lti:jwks")).json()["keys"]}
    # "old" was replaced 40 days ago; "middle" only now, so it stays; the active key always stays.
    assert kids == {middle.kid, recent.kid}
    assert LTIKey.objects.get(active=True) == recent
