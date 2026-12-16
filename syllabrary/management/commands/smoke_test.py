"""Check that a running copy of Syllabrary really works, after an install or update.

Run it right after every deploy, in every environment (development, test and
production). The update commands (syllabrary.sh update, the Linux service's
update) run it for you and roll back automatically when it fails.

It changes nothing. It asks the running web server for the pages a visitor
and an administrator need, so it catches what a unit test can't: a web server
that doesn't start, missing static files, a database update that didn't apply,
a broken security header.

    python manage.py smoke_test                         # the app on this machine
    python manage.py smoke_test --url https://syllabus.example.edu

Exit status 0 when every check passed, 1 otherwise.
"""

from __future__ import annotations

import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from syllabrary import release


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _site_host() -> str:
    for host in settings.ALLOWED_HOSTS:
        host = host.lstrip(".")
        if host and host != "*":
            return host
    return "localhost"


class Command(BaseCommand):
    help = "Check that the running site answers, serves its pages and has every database update applied."

    def add_arguments(self, parser):
        parser.add_argument(
            "--url",
            default="",
            help="The site to check. Default: the app on this machine, http://127.0.0.1:$PORT (8000).",
        )
        parser.add_argument(
            "--host",
            default="",
            help="The site name to ask for when checking this machine by address (default: the first "
            "name in DJANGO_ALLOWED_HOSTS).",
        )
        parser.add_argument("--timeout", type=float, default=10.0, help="Seconds to wait for each page.")

    def handle(self, *args, **options):
        base = (options["url"] or f"http://127.0.0.1:{os.environ.get('PORT', '8000')}").rstrip("/")
        if not base.startswith(("http://", "https://")):
            raise CommandError("--url must start with http:// or https://")
        self.timeout = options["timeout"]
        self.opener = urllib.request.build_opener(_NoRedirect)
        self.headers = {"User-Agent": "Syllabrary smoke test"}
        if urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1"):
            # The app on this machine is reached by address, so name the site it serves,
            # and say the visit came through the HTTPS proxy (as the real visitors' do).
            self.headers["Host"] = options["host"] or _site_host()
            if base.startswith("http://") and settings.SECURE_PROXY_SSL_HEADER:
                self.headers["X-Forwarded-Proto"] = "https"
        elif options["host"]:
            self.headers["Host"] = options["host"]
        self.failures = 0

        self.stdout.write(f"Syllabrary {release.describe()}, {release.environment()} site. Checking {base}")
        self.check_health(base)
        self.check_migrations()
        home = self.check_home(base)
        self.check_stylesheet(base, home)
        self.check_page(base, reverse("login"), "Sign-in page", 200)
        self.check_page(base, reverse("admin:index"), "Administration asks visitors to sign in", 302)

        if self.failures:
            raise CommandError(f"{self.failures} check(s) failed: the site is not working as it should.")
        self.stdout.write(self.style.SUCCESS("Every check passed."))

    # --- helpers ------------------------------------------------------------------

    def report(self, ok: bool, what: str, detail: str = "") -> bool:
        if ok:
            self.stdout.write(f"  OK    {what}")
        else:
            self.failures += 1
            self.stdout.write(f"  FAIL  {what}{': ' + detail if detail else ''}")
        return ok

    def fetch(self, url: str, headers: dict | None = None):
        """(status, headers, body text), or (0, {}, reason) when nothing answered."""
        # Only http(s): handle() refuses any other kind of address.
        request = urllib.request.Request(url, headers=headers or self.headers)  # noqa: S310
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.status, response.headers, response.read(500_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:  # 3xx (not followed), 4xx, 5xx
            return exc.code, exc.headers, ""
        except Exception as exc:  # refused, timed out, bad certificate
            return 0, {}, f"{type(exc).__name__}: {exc}"

    # --- checks -------------------------------------------------------------------

    def check_health(self, base: str) -> None:
        # Load balancers and container platforms probe by address, without a site name.
        status, _, body = self.fetch(f"{base}/healthz", {"User-Agent": self.headers["User-Agent"]})
        self.report(status == 200, "Web server and database answer (/healthz)", f"HTTP {status} {body[:200]}")

    def check_migrations(self) -> None:
        try:
            executor = MigrationExecutor(connection)
            pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        except Exception as exc:
            self.report(False, "Every database update is applied", str(exc))
            return
        self.report(not pending, "Every database update is applied", f"{len(pending)} not applied; run migrate")

    def check_home(self, base: str) -> str:
        status, headers, body = self.fetch(f"{base}/")
        self.report(status == 200, "Home page (Browse syllabi)", f"HTTP {status} {body[:200] if not status else ''}")
        if status == 200:
            csp = headers.get("Content-Security-Policy") or headers.get("Content-Security-Policy-Report-Only")
            self.report(bool(csp), "Security policy header is sent", "no Content-Security-Policy header")
        return body if status == 200 else ""

    def check_stylesheet(self, base: str, home: str) -> None:
        match = re.search(r'href="(/[^"]*?/static/[^"]+\.css|/static/[^"]+\.css)"', home)
        if not match:
            self.report(False, "Stylesheet is served", "the home page links to no stylesheet")
            return
        status, _, _ = self.fetch(base + match.group(1))
        self.report(status == 200, f"Stylesheet is served ({match.group(1)})", f"HTTP {status}; run collectstatic")

    def check_page(self, base: str, path: str, what: str, expected: int) -> None:
        status, _, body = self.fetch(base + path)
        self.report(
            status == expected, what, f"expected HTTP {expected}, got {status} {body[:200] if not status else ''}"
        )
