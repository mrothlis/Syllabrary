"""LTI 1.3 endpoints: OIDC login, launch, key set, Deep Linking, and setup info.

A launch shows the course's syllabus right inside the LMS. Students need no
Syllabrary account. Instructors also get a button that opens the editor in a
new tab, signed in through a single-use link, because browsers block the
cookies a framed page would need to keep someone signed in.

An LMS account is tied to a Syllabrary login (an LTIUser) the first time an
instructor uses it. By default that takes one normal sign-in to Syllabrary
(campus sign-in or a password), which proves the person owns both accounts.
A platform with trust_email_for_linking on links by the LMS email instead,
for the Instructor role only and never to an administrator account.
"""

from __future__ import annotations

import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model, login
from django.contrib.auth.views import redirect_to_login
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt

from integrations.models import LTIContextLink, LTIHandoff, LTIPlatform, LTIUsedToken, LTIUser
from syllabrary import access, audit
from syllabrary.accounts import create_login
from syllabrary.models import Instructor, Section, Syllabus, term_order
from syllabrary.views import syllabus_context

from . import lti13
from .base import LaunchContext, SectionKey, parse_section_param
from .keys import public_jwks

STATE_COOKIE = "syllabrary_lti_state"
SECTION_PARAM = "syllabrary_section"
TOKEN_SALT = "syllabrary.lti.launch"
# Course-linking and Deep Linking forms inside the LMS: each token works once, for 15 minutes.
TOKEN_MAX_AGE = 15 * 60
HANDOFF_MAX_AGE = timedelta(minutes=5)
LINK_SALT = "syllabrary.lti.link-account"
LINK_MAX_AGE = 15 * 60


# --- Helpers ------------------------------------------------------------------------


def _framable(response: HttpResponse, platform: LTIPlatform | None = None) -> HttpResponse:
    """Let the LMS show this page in a frame (and only the LMS, when it is known)."""
    response.xframe_options_exempt = True
    # Read by syllabrary.security_headers, which writes the whole policy.
    # An error before the LMS is known can be shown in any frame: it holds nothing private.
    response.csp_frame_ancestors = platform.frame_ancestors() if platform is not None else ["*"]
    return response


def _error(request, message: str, platform: LTIPlatform | None = None, status: int = 400) -> HttpResponse:
    resp = render(request, "lti/error.html", {"message": message, "embedded": True}, status=status)
    return _framable(resp, platform)


def _launch_url(request) -> str:
    return request.build_absolute_uri(reverse("lti:launch"))


def _sections(keys: list[SectionKey]) -> list[Section]:
    if not keys:
        return []
    q = Q()
    for k in keys:
        q |= Q(term__code=k.term_code, crn=k.crn)
    found = {(s.term.code, s.crn): s for s in Section.objects.filter(q).select_related("course", "term")}
    return [found[(k.term_code, k.crn)] for k in keys if (k.term_code, k.crn) in found]


def resolve_sections(platform: LTIPlatform, ctx: LaunchContext) -> tuple[list[Section], str]:
    """The SIS sections behind this LMS course, and which rule found them.

    Order: a section named by a Deep Linking link, then the instructor's own
    choice for this course, then the platform's pattern rule.
    """
    if ctx.custom.get(SECTION_PARAM):
        found = _sections(parse_section_param(ctx.custom[SECTION_PARAM]))
        if found:
            return found, "link"
    if ctx.context_id:
        link = LTIContextLink.objects.filter(platform=platform, context_id=ctx.context_id).first()
        if link:
            found = list(link.sections.select_related("course", "term"))
            if found:
                return found, "chosen"
    rule = platform.mapping_rule()
    found = _sections(rule.sections_for(ctx))
    return found, ("pattern" if found else "")


def match_user(platform: LTIPlatform, claims: dict, ctx: LaunchContext | None = None):
    """The Syllabrary login for a teaching launch.

    An LMS account already linked (an LTIUser) gives its login. Otherwise,
    only on a platform with trust_email_for_linking on, and only for the
    Instructor role, the LMS email is matched to an instructor from the
    schedule (creating a login with no password if they have none), else to
    an existing login, and the link is saved. Staff and admin logins are
    never matched by email: an administrator links those by hand in the
    admin, under LTI users. Everyone else links by signing in once
    (see link_account).
    """
    sub = str(claims.get("sub", ""))
    linked = LTIUser.objects.filter(platform=platform, sub=sub).select_related("user").first() if sub else None
    if linked:
        return linked.user if linked.user.is_active else None
    if not platform.trust_email_for_linking:
        return None
    if ctx is None or not ctx.is_course_instructor:
        return None
    email = str(claims.get("email") or "").strip()
    if not sub or not email:
        return None
    user = None
    instructors = list(Instructor.objects.filter(email__iexact=email)[:2])
    if len(instructors) == 1:
        inst = instructors[0]
        if inst.user_id is None:
            create_login(inst)
            inst.user.set_unusable_password()
            inst.user.save(update_fields=["password"])
        user = inst.user
    else:
        users = list(get_user_model().objects.filter(email__iexact=email, is_active=True)[:2])
        user = users[0] if len(users) == 1 else None
    if user is None or user.is_staff or user.is_superuser or not user.is_active:
        return None
    LTIUser.objects.create(platform=platform, sub=sub, user=user)
    return user


def _teacher_sections(user):
    if user is None:
        return Section.objects.none()
    qs = Section.objects.select_related("course", "term").order_by(
        *term_order("term"), "course__subject", "course__number", "section_number"
    )
    return qs if user.is_staff else qs.filter(pk__in=access.startable_sections(user).values("pk"))


def _handoff_url(request, user, next_url: str) -> str:
    LTIHandoff.objects.filter(created__lt=timezone.now() - HANDOFF_MAX_AGE).delete()
    h = LTIHandoff.objects.create(token=secrets.token_urlsafe(32), user=user, next_url=next_url)
    return request.build_absolute_uri(reverse("lti:continue", args=[h.token]))


def _link_account_url(request, platform: LTIPlatform, claims: dict) -> str:
    """A link (for a new tab) where an unlinked instructor signs in once to link their LMS account."""
    sub = str(claims.get("sub", ""))
    if not sub:
        return ""
    name = str(claims.get("name") or " ".join(str(claims.get(k) or "") for k in ("given_name", "family_name")))
    token = signing.dumps(
        {"platform": platform.pk, "sub": sub, "name": name.strip()[:150], "email": str(claims.get("email") or "")},
        salt=LINK_SALT,
        compress=True,
    )
    return request.build_absolute_uri(reverse("lti:link_account", args=[token]))


def _sign(data: dict) -> str:
    data = {k: v for k, v in data.items() if k != "jti"}
    return signing.dumps({**data, "jti": secrets.token_urlsafe(16)}, salt=TOKEN_SALT, compress=True)


def _unsign(token: str) -> dict:
    """The data in a page token from a launch. Each token works once."""
    expired = "This page has expired. Open the link from your course again."
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_MAX_AGE)
    except signing.BadSignature as exc:
        raise lti13.LTIError(expired) from exc
    LTIUsedToken.objects.filter(created__lt=timezone.now() - timedelta(seconds=TOKEN_MAX_AGE)).delete()
    try:
        with transaction.atomic():
            LTIUsedToken.objects.create(jti=str(data.get("jti", ""))[:64])
    except IntegrityError as exc:
        raise lti13.LTIError("This form was already sent. Open the link from your course again.") from exc
    return data


def _syllabus_for(sections: list[Section], published_only: bool) -> Syllabus | None:
    if not sections:
        return None
    qs = Syllabus.objects.filter(sections__in=sections).select_related("course", "term", "template").distinct()
    if published_only:
        qs = qs.filter(status=Syllabus.Status.PUBLISHED)
    return qs.order_by("-published_at", "-updated").first()


def _render_course(request, platform: LTIPlatform, launch: dict, link_account_url: str = "") -> HttpResponse:
    """The page an LMS course link shows, for a student or an instructor."""
    sections = _sections([SectionKey(t, c) for t, c in launch["sections"]])
    user = get_user_model().objects.filter(pk=launch.get("user")).first() if launch.get("user") else None
    published = _syllabus_for(sections, published_only=True)
    ctx = {
        "embedded": True,
        "platform": platform,
        "sections": sections,
        "course_title": launch.get("context_title", ""),
        "teacher": launch["teacher"],
        "matched_user": user,
        "how": launch.get("how", ""),
        "preselected": {s.pk for s in sections},
        "error": launch.get("error", False),
        "link_account_url": link_account_url,
    }
    if launch["teacher"] and user is not None:
        own = (
            access.editable_syllabi(user).filter(sections__in=sections).order_by("-updated").first()
            if sections
            else None
        )
        if own:
            next_url = reverse("syllabrary:edit_step", args=[own.uuid, 1])
        else:
            next_url = reverse("syllabrary:my_syllabi")
        ctx.update(
            {
                "own": own,
                "editor_url": _handoff_url(request, user, next_url),
                "choices": _teacher_sections(user)[:200],
                "token": _sign({**launch, "action": "link"}),
                "can_relink": bool(launch.get("context_id")) and launch.get("how") != "link",
            }
        )
    if published:
        ctx.update(syllabus_context(published))
        template = "lti/syllabus.html"
    else:
        template = "lti/no_syllabus.html"
    return _framable(render(request, template, ctx), platform)


# --- Endpoints -----------------------------------------------------------------------


@csrf_exempt
@xframe_options_exempt
def oidc_login(request):
    """Step 1 of a launch: the LMS asks us to start an OpenID Connect sign-in."""
    data = request.POST if request.method == "POST" else request.GET
    try:
        platform = lti13.find_platform(data.get("iss", ""), data.get("client_id", ""))
        if not data.get("login_hint"):
            raise lti13.LTIError("The login request has no login_hint.")
        deployment = data.get("lti_deployment_id")
        if deployment and not platform.accepts_deployment(deployment):
            raise lti13.LTIError("This LMS deployment is not registered with Syllabrary.")
    except lti13.LTIError as exc:
        return _error(request, str(exc))
    state = lti13.begin_login(platform)
    params = lti13.auth_params(platform, state, _launch_url(request), data)
    sep = "&" if "?" in platform.auth_login_url else "?"
    response = redirect(platform.auth_login_url + sep + urlencode(params))
    # Browsers that allow it send this back with the launch; it ties the launch to this browser.
    secure = request.is_secure()
    response.set_cookie(
        STATE_COOKIE,
        state.state,
        max_age=int(lti13.STATE_MAX_AGE.total_seconds()),
        httponly=True,
        secure=secure,
        samesite="None" if secure else "Lax",
    )
    return response


@csrf_exempt
@xframe_options_exempt
def launch(request):
    """Step 2: the LMS posts a signed id_token. Validate it, then show the course's syllabus."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    try:
        platform, claims = lti13.validate_launch(
            request.POST.get("id_token", ""), request.POST.get("state", ""), request.COOKIES.get(STATE_COOKIE) or None
        )
    except lti13.LTIError as exc:
        # No network address: the launch could be a student's, and nothing here says who it was.
        audit.record("lti.launch_refused", request, include_ip=False, reason=str(exc))
        return _error(request, str(exc))

    ctx = lti13.launch_context(platform, claims)
    platform.last_launch = {**ctx.identifiers(), "message_type": ctx.message_type, "deployment_id": ctx.deployment_id}
    platform.last_launch_at = timezone.now()
    platform.save(update_fields=["last_launch", "last_launch_at"])

    teacher = ctx.is_instructor
    user = match_user(platform, claims, ctx) if teacher else None
    link_account_url = _link_account_url(request, platform, claims) if teacher and user is None else ""
    # Students are not identified: only that a launch happened, for which course,
    # and their role. Not even their network address is kept.
    audit.record(
        "lti.launch",
        request,
        include_ip=teacher,
        user=user,
        platform=platform.name,
        role="instructor" if teacher else "student",
        course=ctx.context_title or ctx.context_label or ctx.context_id,
        matched_login="yes" if user else "no",
    )
    sections, how = resolve_sections(platform, ctx)
    launch_data = {
        "platform": platform.pk,
        "context_id": ctx.context_id,
        "context_title": ctx.context_title or ctx.context_label,
        "teacher": teacher,
        "user": user.pk if user else None,
        "sections": [(s.term.code, s.crn) for s in sections],
        "how": how,
    }

    if ctx.message_type == lti13.DEEP_LINKING:
        if not teacher:
            return _error(request, "Only instructors can add a syllabus link to a course.", platform, 403)
        dl = claims[lti13.DL_CLAIM + "deep_linking_settings"]
        token = _sign(
            {
                **launch_data,
                "action": "deep_link",
                "deployment_id": ctx.deployment_id,
                "dl": {k: dl.get(k) for k in ("deep_link_return_url", "accept_types", "data")},
            }
        )
        resp = render(
            request,
            "lti/deep_link.html",
            {
                "embedded": True,
                "matched_user": user,
                "choices": _teacher_sections(user)[:200],
                "preselected": {s.pk for s in sections},
                "course_title": launch_data["context_title"],
                "token": token,
                "link_account_url": link_account_url,
            },
        )
        return _framable(resp, platform)

    response = _render_course(request, platform, launch_data, link_account_url)
    response.delete_cookie(STATE_COOKIE)
    return response


@csrf_exempt
@xframe_options_exempt
def link_course(request):
    """An instructor picks the sections an LMS course is for (when no rule matched)."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    try:
        data = _unsign(request.POST.get("token", ""))
        if (
            data.get("action") != "link"
            or not data.get("teacher")
            or not data.get("user")
            or not data.get("context_id")
        ):
            raise lti13.LTIError("Only a matched instructor can link this course.")
        platform = LTIPlatform.objects.get(pk=data["platform"], active=True)
    except (lti13.LTIError, LTIPlatform.DoesNotExist) as exc:
        return _error(request, str(exc) or "This LMS is no longer registered.")
    user = get_user_model().objects.get(pk=data["user"])
    chosen = list(_teacher_sections(user).filter(pk__in=request.POST.getlist("sections")))
    if not chosen:
        return _render_course(request, platform, {**data, "error": True})
    link, _ = LTIContextLink.objects.update_or_create(
        platform=platform,
        context_id=data["context_id"],
        defaults={"context_title": data.get("context_title", "")[:255], "linked_by": user},
    )
    link.sections.set(chosen)
    audit.record("lti.course_linked", request, user=user, object=link.context_title, sections=len(chosen))
    data.update({"sections": [(s.term.code, s.crn) for s in chosen], "how": "chosen"})
    return _render_course(request, platform, data)


@csrf_exempt
@xframe_options_exempt
def deep_link(request):
    """Return the chosen sections to the LMS as a link to place in the course."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    try:
        data = _unsign(request.POST.get("token", ""))
        if data.get("action") != "deep_link" or not data.get("user"):
            raise lti13.LTIError("Only a matched instructor can add a syllabus link.")
        platform = LTIPlatform.objects.get(pk=data["platform"], active=True)
    except (lti13.LTIError, LTIPlatform.DoesNotExist) as exc:
        return _error(request, str(exc) or "This LMS is no longer registered.")
    user = get_user_model().objects.get(pk=data["user"])
    chosen = list(_teacher_sections(user).filter(pk__in=request.POST.getlist("sections")))
    if not chosen:
        return _error(request, "Choose at least one section.", platform)

    first = chosen[0]
    title = f"Syllabus: {first.course.subject} {first.course.number}"
    accept = data["dl"].get("accept_types") or ["ltiResourceLink"]
    if "ltiResourceLink" in accept:
        item = {
            "type": "ltiResourceLink",
            "title": title,
            "url": _launch_url(request),
            "custom": {SECTION_PARAM: ",".join(f"{s.term.code}:{s.crn}" for s in chosen)},
        }
    elif "link" in accept:
        item = {
            "type": "link",
            "title": title,
            "url": request.build_absolute_uri(reverse("syllabrary:section_link", args=[first.term.code, first.crn])),
        }
    else:
        return _error(request, "This LMS does not accept links from Syllabrary here.", platform)

    if data.get("context_id"):
        link, _ = LTIContextLink.objects.update_or_create(
            platform=platform,
            context_id=data["context_id"],
            defaults={"context_title": data.get("context_title", "")[:255], "linked_by": user},
        )
        link.sections.set(chosen)
        audit.record("lti.course_linked", request, user=user, object=link.context_title, sections=len(chosen))

    claims = {
        lti13.CLAIM + "deployment_id": data["deployment_id"],
        lti13.DL_CLAIM + "deep_linking_settings": data["dl"],
    }
    jwt_value = lti13.deep_linking_response(platform, claims, [item])
    resp = render(
        request,
        "lti/deep_link_return.html",
        {
            "embedded": True,
            "return_url": data["dl"]["deep_link_return_url"],
            "jwt": jwt_value,
            "title": title,
        },
    )
    return _framable(resp, platform)


def continue_to_editor(request, token):
    """The single-use link from a launch: confirm, then sign the instructor in here and open the editor.

    Opening the link (GET) only shows a "Continue as NAME" page, so link
    checkers and previews that fetch it sign nobody in. The button sends a
    form (POST, with a CSRF token) that uses up the link and signs in.
    """
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    handoff = (
        LTIHandoff.objects.filter(token=token, created__gte=timezone.now() - HANDOFF_MAX_AGE)
        .select_related("user")
        .first()
    )
    if handoff is None or not handoff.user.is_active:
        LTIHandoff.objects.filter(token=token).delete()
        return render(
            request,
            "lti/error.html",
            {
                "message": "This sign-in link has expired or was already used. Open the syllabus from your course again.",
            },
            status=410,
        )
    if request.method == "GET":
        return render(request, "lti/continue.html", {"person": handoff.user})
    if not LTIHandoff.objects.filter(pk=handoff.pk).delete()[0]:
        return render(
            request,
            "lti/error.html",
            {"message": "This sign-in link was already used. Open the syllabus from your course again."},
            status=410,
        )
    login(request, handoff.user, backend="django.contrib.auth.backends.ModelBackend")
    audit.record("lti.editor_opened", request, user=handoff.user)
    next_url = handoff.next_url if handoff.next_url.startswith("/") and not handoff.next_url.startswith("//") else "/"
    return redirect(next_url)


def _link_page(request, title: str, message: str, status: int = 200, **extra) -> HttpResponse:
    return render(request, "lti/link_account.html", {"title": title, "message": message, **extra}, status=status)


def link_account(request, token):
    """Link an LMS account to a Syllabrary login by signing in to Syllabrary once.

    The launch gives an unlinked instructor this link, signed and valid for
    15 minutes. They open it in a new tab, sign in the usual way (campus
    sign-in or a password), confirm, and from then on their LMS account opens
    their Syllabrary login. Administrator accounts are linked only by hand,
    in the admin (LTI users).
    """
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    try:
        data = signing.loads(token, salt=LINK_SALT, max_age=LINK_MAX_AGE)
        platform = LTIPlatform.objects.get(pk=data["platform"], active=True)
    except (signing.BadSignature, LTIPlatform.DoesNotExist, KeyError):
        return _link_page(
            request,
            "This link has expired",
            "Links to connect your LMS account work for 15 minutes. Open Syllabrary from your course again "
            "and use the new link.",
            status=410,
        )
    existing = LTIUser.objects.filter(platform=platform, sub=data["sub"]).select_related("user").first()
    if existing:
        return _link_page(
            request,
            "Your LMS account is already connected",
            "Go back to your course and reload the page. If it still does not work, ask your Syllabrary "
            "administrator to check your account under LTI users.",
            status=410,
        )
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
    user = request.user
    if user.is_staff or user.is_superuser:
        audit.record("lti.link_refused", request, platform=platform.name, reason="administrator account")
        return _link_page(
            request,
            "Administrator accounts are connected by hand",
            "You are signed in to an administrator account. To keep those accounts safe, Syllabrary does not "
            "connect them to an LMS account this way. Another administrator can connect it in the admin pages, "
            "under LTI users, or you can sign out and sign in with your everyday instructor account.",
            status=403,
        )
    lms_email = str(data.get("email") or "").strip()
    if lms_email and user.email and lms_email.lower() != user.email.strip().lower():
        audit.record("lti.link_refused", request, platform=platform.name, reason="email differs")
        return _link_page(
            request,
            "These accounts have different email addresses",
            f"Your LMS account's email address is {lms_email}, but you are signed in to Syllabrary as "
            f"{user.email}. Sign out and sign in with the matching account, or ask your Syllabrary "
            "administrator to connect your accounts by hand.",
            status=403,
        )
    context = {"platform": platform, "lms_name": data.get("name", ""), "lms_email": lms_email, "person": user}
    if request.method == "GET":
        return _link_page(request, "Connect your LMS account", "", confirm=True, **context)
    try:
        with transaction.atomic():
            LTIUser.objects.create(platform=platform, sub=data["sub"], user=user)
    except IntegrityError:
        pass  # linked a moment ago (for example, the button pressed twice)
    audit.record("lti.account_linked", request, user=user, platform=platform.name)
    return _link_page(
        request,
        "Your LMS account is connected",
        "Go back to your course and reload the page: the instructor tools will be there from now on. "
        "You can close this tab.",
        done=True,
        **context,
    )


def jwks(request):
    """The tool's public keys, for the LMS to verify Deep Linking responses."""
    return JsonResponse(public_jwks())


@staff_member_required
def setup(request):
    """The URLs and settings an LMS administrator needs to register Syllabrary."""

    def url(name):
        return request.build_absolute_uri(reverse(name))

    return render(
        request,
        "lti/setup.html",
        {
            "urls": {
                "domain": request.get_host(),
                "login": url("lti:login"),
                "launch": url("lti:launch"),
                "jwks": url("lti:jwks"),
                "deep_link": url("lti:launch"),
            },
            "platforms": LTIPlatform.objects.all(),
            "section_param": SECTION_PARAM,
            "is_https": request.is_secure(),
        },
    )
