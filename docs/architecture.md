# How Syllabrary is built

For developers and IT staff who will maintain or review the code. For what
it does, see the [feature guide](feature-guide.md); for security, see
[security.md](security.md).

## The big picture

Syllabrary is one ordinary Django web application with one database. There
is no separate front-end build, no message queue and no background worker:
pages are rendered on the server, and the few scheduled jobs (schedule sync,
backups) are management commands run by cron, systemd timers or the Windows
Task Scheduler.

```
 Students, faculty, chairs, admins          LMS (D2L, Canvas, ...)
            |  HTTPS                                |  LTI 1.3
            v                                       v
   Reverse proxy (Caddy, nginx, IIS, cloud load balancer)
            |
            v
   Django app (gunicorn on Linux, waitress on Windows)
     |-- syllabrary/     syllabi, templates, versions, CVs, compliance
     |-- integrations/   SIS adapters (schedule in) and LTI (LMS links)
     |-- config/         settings from environment variables, URLs, SSO
            |
            v
   Database (PostgreSQL recommended; SQL Server, MySQL, SQLite for tests)

   Scheduled: manage.py sync_sis  <- read-only SIS views, Banner 9 class search, or CSV files (fallback)
              then the instructor directory <- a read-only database view or URL, or a CSV/JSON file (fallback)
              then the department table     <- a view or URL, the SIS course catalog, or a CSV/JSON file (fallback)
   Optional:  institutional identity provider (SAML 2.0 / OpenID Connect)
```

## Code layout

| Path | What is there |
|---|---|
| `config/settings.py` | Every setting, read from environment variables (or `.env`). Nothing institution-specific is hard-coded |
| `config/sso.py` | Builds the single sign-on settings from `SSO_*` variables |
| `config/urls.py` | Top-level URLs: admin, sign-in, LTI, SSO, the app |
| `syllabrary/models.py` | The data: site settings, terms, courses, sections, instructors, templates and their sections, colleges, departments and shared text, syllabi, published versions, faculty CVs |
| `syllabrary/views.py` | Public library, syllabus pages, version archive, and the faculty editor |
| `syllabrary/faculty_views.py` | Instructor pages and the CV editor |
| `syllabrary/compliance.py` | The compliance dashboard and CSV export |
| `syllabrary/versions.py` | Snapshots and comparisons of published versions |
| `syllabrary/richtext.py` | The allow-list HTML sanitizer for formatted text |
| `syllabrary/sync.py`, `importer.py` | Loading the course schedule from an adapter or an upload |
| `syllabrary/docimport/` | Reading existing Word and PDF syllabi into drafts |
| `syllabrary/sso.py` | Who someone is after single sign-on, and which account they get |
| `syllabrary/directory.py` | The instructor directory: saving the IT department's table, matching it to the schedule, and looking people up at sign-in |
| `syllabrary/departments.py`, `department_views.py` | The department mapping: which department each course belongs to (used by the dashboard, access and shared text), filling gaps from the department table, and the Departments page |
| `integrations/departments/` | Department table sources: the SIS course catalog, CSV/JSON files or addresses, a database view |
| `syllabrary/login_throttle.py` | Slowing down password guessing |
| `syllabrary/security_headers.py` | Content Security Policy and Permissions-Policy |
| `syllabrary/audit.py`, `log_format.py` | The audit trail and JSON log lines |
| `syllabrary/health.py` | `/healthz` for load balancers |
| `syllabrary/sitecheck.py`, `alerts.py`, `mail.py` | The Site check page's checks, the hourly health alerts (`check_health`), and outgoing email through the mail relay |
| `syllabrary/new_term.py`, `health_views.py` | The Start a new term checklist, and the Site check and Start a new term pages |
| `syllabrary/management/commands/` | Command-line jobs: `sync_sis`, `setup_site`, `import_syllabi`, `prefill_drafts` and others |
| `syllabrary/management/commands/` | Command-line jobs: `sync_sis`, `sync_directory`, `setup_site`, `import_syllabi`, `prefill_drafts` and others |
| `syllabrary/templates/`, `templates/` | Server-rendered HTML. A `THEME_DIR` folder can override any template |
| `syllabrary/static/` | Stylesheets and a few small scripts (rich text editor, unsaved-changes warning, copy buttons, print, LMS return) |
| `integrations/sis/` | Schedule adapters: `sql_adapter` (read-only views), `banner_ssb`, `csv_adapter` (files), `ethos` (stub), and `registry` for third-party plug-ins |
| `integrations/directory/` | Instructor directory sources: `file_source` (CSV or JSON, file or https), `sql_source` (read-only view), and `registry` for add-on sources |
| `integrations/lms/` | LTI 1.3 (`lti13.py` validates launches; `views.py` serves them) |
| `tests/` | pytest tests (Python) and `tests/browser/` (accessibility and security-policy checks in Chromium) |
| `deploy/` | Caddy, Linux (systemd, nginx) and Windows (IIS) files |
| `syllabrary.sh` | The helper for Docker installs: configure, start, backup, restore, update, check |

## Key design decisions

- **Settings from the environment.** The same code and Docker image run at
  any institution; branding and templates live in the database and are set
  in the admin.
- **The schedule is read, never written.** Syllabrary reads terms, courses,
  sections and instructors from the SIS and keeps its own syllabi. It never
  writes back to the SIS.
- **Published versions are immutable.** Publishing makes a new
  `SyllabusVersion` holding a full snapshot of every section's text, so the
  archive shows exactly what was public, even after templates change.
- **Shared text is locked.** Institution, college and department policy
  sections are edited by administrators; when they change, published
  syllabi get a new version automatically.
- **Adapters for the outside world.** SIS and LMS differences live in
  adapters (`integrations/`). New SIS adapters can be separate Python
  packages registered by entry point (see [sis-adapters.md](sis-adapters.md)).
- **LTI 1.3 written on PyJWT.** The common Python LTI library has had no
  release since 2022, so the small part of the standard Syllabrary needs is
  implemented directly and covered by tests.
- **Few dependencies.** Django, a database driver, PyJWT, whitenoise, nh3
  (HTML cleaning), django-allauth (single sign-on), python-docx and pypdf
  (import), gunicorn or waitress. Each one is a package IT staff may have to
  review, so new ones need a good reason.

## Quality checks

Every pull request runs, in GitHub Actions:

| Check | Tool |
|---|---|
| Code style and common bugs | `ruff check` and `ruff format --check` |
| Tests, with at least 85% of code covered | pytest, on PostgreSQL |
| Missing database migrations | `manage.py makemigrations --check` |
| Production settings | `manage.py check --deploy` |
| Known vulnerabilities in dependencies | pip-audit on `requirements-lock.txt` |
| Accessibility (WCAG 2.1 A and AA, automated) and security policy | axe-core in Chromium (`tests/browser`) |
| Container builds, starts unprivileged and is healthy | Docker |
| Container runs the way cloud platforms run it (read-only, random user) | `tests/container/smoke.sh` |
| Known vulnerabilities in the container image (fixable high and critical) | Grype (`anchore/scan-action`) |

Each release tag also runs `.github/workflows/release.yml`, which builds,
smoke-tests, scans, signs and publishes the release image and attaches its
SBOMs ([releases.md](releases.md)), and repeats that for the newest release
every Monday.

See [CONTRIBUTING.md](../CONTRIBUTING.md) to run them yourself.
