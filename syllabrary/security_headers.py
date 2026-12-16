"""Browser security headers: Content Security Policy and Permissions Policy.

Django's SecurityMiddleware already sends X-Content-Type-Options, the
Referrer-Policy and Cross-Origin-Opener-Policy, and XFrameOptionsMiddleware
sends X-Frame-Options. This adds the two it does not:

* Content-Security-Policy tells the browser to run scripts only from this
  site's own files, so even if harmful text got into a page it could not run.
  Pages shown inside the LMS (LTI) say which LMS may frame them by setting
  ``response.csp_frame_ancestors``; everything else may be framed only by
  this site.
* Permissions-Policy turns off browser features Syllabrary never uses
  (camera, microphone, location, payments, USB).

Settings (environment variables, read in config/settings.py):

* ``CSP_POLICY`` replaces the whole policy, for institutions with their own rules.
  Leave it unset to use DEFAULT_POLICY below.
* ``CSP_REPORT_ONLY=true`` sends the policy as Content-Security-Policy-Report-Only,
  so the browser only reports what it would block. Useful while trying out a
  custom policy.
"""

from __future__ import annotations

from django.conf import settings

# 'unsafe-inline' is allowed for styles only: templates use a few style
# attributes (progress bars, widths) and the brand color. Inline styles
# cannot run code. Scripts must be files served by this site.
DEFAULT_POLICY = {
    "default-src": "'self'",
    "script-src": "'self'",
    "style-src": "'self' 'unsafe-inline'",
    # Logos may be hosted on other institutional sites; rich text may include images later.
    "img-src": "'self' data: https:",
    "font-src": "'self' data:",
    "connect-src": "'self'",
    "object-src": "'none'",
    "base-uri": "'self'",
    "frame-ancestors": "'self'",
}

PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

# PDFs people upload (faculty CVs) open in a sandbox: as a unique origin with
# no scripts, forms or popups that could reach this site's pages or cookies.
# Browsers' built-in PDF viewers still show the file.
PDF_POLICY = "sandbox"


def parse_policy(text: str) -> dict[str, str]:
    policy: dict[str, str] = {}
    for part in text.split(";"):
        name, _, value = part.strip().partition(" ")
        if name:
            policy[name.lower()] = value.strip()
    return policy


def build_policy(frame_ancestors: list[str] | None = None) -> str:
    custom = getattr(settings, "CSP_POLICY", "")
    policy = parse_policy(custom) if custom else dict(DEFAULT_POLICY)
    if frame_ancestors is not None:
        policy["frame-ancestors"] = " ".join(["'self'", *frame_ancestors])
    return "; ".join(f"{name} {value}".strip() for name, value in policy.items())


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        # A test or development copy must not show up in search results next to the real site.
        if settings.SYLLABRARY_ENVIRONMENT != "production":
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        content_type = response.get("Content-Type", "")
        if content_type.startswith("application/pdf"):
            response.headers.setdefault("Content-Security-Policy", PDF_POLICY)
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            return response
        # Other downloads need no page policy.
        if not content_type.startswith("text/html"):
            return response
        header = "Content-Security-Policy-Report-Only" if settings.CSP_REPORT_ONLY else "Content-Security-Policy"
        if header not in response.headers:
            response.headers[header] = build_policy(getattr(response, "csp_frame_ancestors", None))
        return response
