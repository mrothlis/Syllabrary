# Administration and configuration reference

> **Installing for the first time?** Follow the step-by-step
> [installation guide](INSTALL.md) instead. It assumes no Linux experience
> and uses the `syllabrary.sh` helper for every task. This page is the
> reference behind it: how the pieces fit, **every setting**, and options the
> step-by-step guides don't cover.

This reference is for the people who run Syllabrary at a college or
university: IT staff, an academic technology team, or a faculty member
running a pilot. It covers settings, connecting your course schedule and
LMS, making it look and read like your institution, and keeping it running.
Words such as [SIS](glossary.md#sis), [LMS](glossary.md#lms) and
[reverse proxy](glossary.md#reverse-proxy) are explained in the
[glossary](glossary.md).

Syllabrary contains nothing specific to any one institution. Your name, logo,
colors, policy text, departments and connection details are all settings, so
you never need to change the code.

To see what each feature looks like for faculty, chairs, students and
administrators, read the companion [feature guide](feature-guide.md).

> **Status.** Syllabrary is an alpha release (v0.9.1-alpha): expect changes
> before 1.0. The editor, public library,
> schedule sync (read-only SIS views, Banner 9 class search, or CSV files), compliance dashboard, CVs, LTI 1.3
> and single sign-on (SAML 2.0 and OpenID Connect) work. The Ellucian
> Ethos adapter is planned. LTI has been tested against the saLTIre test
> platform, not yet against a production LMS, and sign-on has not yet been
> tested with a live institutional identity provider.

## Contents

1. [How the pieces fit](#1-how-the-pieces-fit)
2. [Plan your installation](#2-plan-your-installation)
3. [Install options](#3-install-options)
4. [Settings reference](#4-settings-reference)
5. [Connect your course schedule](#5-connect-your-course-schedule)
6. [Faculty accounts and sign-in](#6-faculty-accounts-and-sign-in)
7. [Connect your LMS](#7-connect-your-lms)
8. [Brand it](#8-brand-it)
9. [Build your syllabus template](#9-build-your-syllabus-template)
10. [Colleges, departments, chairs and shared text](#10-colleges-departments-chairs-and-shared-text)
11. [Optional features](#11-optional-features)
12. [Scheduled jobs](#12-scheduled-jobs)
13. [Backups, upgrades and monitoring](#13-backups-upgrades-and-monitoring)
14. [Security and privacy checklist](#14-security-and-privacy-checklist)
15. [Go-live checklist](#15-go-live-checklist)
16. [Troubleshooting](#16-troubleshooting)

## 1. How the pieces fit

Syllabrary is one web application (Python 3.10 or newer, Django 5.2 LTS) and one
database. It ships as a [Docker](glossary.md#docker) image, and can also run
as an ordinary Linux service or under Windows IIS.

| Piece | What it does | What you provide |
|---|---|---|
| Web app | Faculty editor, public library, admin, compliance dashboard, LTI tool | A Linux or Windows server, or a container platform |
| Database | Everything: schedule, syllabi, CV PDFs, settings, LTI keys | PostgreSQL (tested on every change), Microsoft SQL Server or MySQL/MariaDB; SQLite for trials only. See [Databases](install/databases.md). |
| HTTPS proxy | TLS in front of the app | Caddy (included), nginx, IIS, Apache, or a cloud load balancer |
| SIS adapter | Reads terms, sections and instructors every night, read only | Read-only views of the schedule from IT staff, or access to Banner 9 public class search (CSV exports as a fallback) |
| LMS (optional) | Opens the right syllabus inside each course | An LTI 1.3 registration by your LMS administrator |

Syllabrary never writes to your SIS or LMS, and it stores no student records.
There is no file storage to manage: CV PDFs are kept in the database.

## 2. Plan your installation

Bring this table to your IT department. Each row is a setting or an adapter,
not a code change.

| Topic | Decide or ask | Where it goes |
|---|---|---|
| Hosting | A Linux VM, a Windows Server with IIS, or a container platform | [Choose your setup](INSTALL.md) |
| Database | PostgreSQL (included with the Docker setup), or a database and login from IT | `DATABASE_URL` |
| Web address | A hostname such as `syllabus.example.edu` and a TLS certificate | `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_BEHIND_HTTPS_PROXY` |
| Course schedule | Two read-only views of the schedule in the SIS database and an account for them, or approval to read Banner 9's public class search; a nightly CSV export only if neither is possible | `SIS_ADAPTER` and related settings ([section 5](#5-connect-your-course-schedule)) |
| Instructor directory | A read-only view (or web address) of instructor IDs, institutional emails and sign-in IDs, if the schedule lacks them | `INSTRUCTOR_DIRECTORY_*` ([instructor-directory.md](instructor-directory.md)) |
| Sign-in | Local passwords, SSO (SAML 2.0 or OpenID Connect), or both | [Section 6](#6-faculty-accounts-and-sign-in) |
| LMS | Who registers LTI 1.3 tools, and whether course codes include the term and section ID | [Section 7](#7-connect-your-lms) |
| Policy text | Approved wording for institution-wide syllabus statements | Admin, Syllabus templates and Shared sections |
| Departments | Which department and college own each subject or course (a read-only view of the official table from IT, the SIS catalog, or by hand), and who chairs each | [Departments page](departments.md); chairs in Admin, Departments |
| Backups | Database backup schedule and retention | `syllabrary.sh backup`, or your usual database backups |
| Reviews | Your institution's software, security, accessibility and records reviews | Before go-live; see [For decision makers](adopting.md) |

**Sizing.** Syllabrary is light: server-rendered pages and a small database.
As a rough starting point (not a benchmark), a small VM with 2 vCPU and 4 GB
RAM should run the app and PostgreSQL for a few thousand sections. The database
grows mainly with CV PDFs (5 MB each at most by default).

## 3. Install options

Each way of installing has its own step-by-step guide; this section only
points to them and adds two notes for IT staff who already run their own
platforms.

- **Try it on your own computer** with fictional data, in about 20 minutes:
  [Appendix A of the Linux guide](install/linux-docker.md#appendix-a-try-it-on-your-own-windows-or-mac-computer).
- **Install for production**: [choose your setup](INSTALL.md). The
  [Linux server with Docker](install/linux-docker.md) guide is the
  recommended and most tested path; there are also guides for
  [Linux without Docker](install/linux-service.md),
  [Windows Server with IIS](install/windows-iis.md), [Azure](install/azure.md),
  [AWS](install/aws.md) and [Google Cloud](install/google-cloud.md).

Do **not** run `setup_demo` on a production install; it creates sample
accounts and data.

<a id="option-b-your-own-container-platform"></a>
### Your own container platform

Build the image from the `Dockerfile` (or from your CI) and run it on
Kubernetes, OpenShift, Azure Container Apps, AWS ECS or similar, pointing
`DATABASE_URL` at a managed database such as Amazon RDS, Azure Database for
PostgreSQL or Cloud SQL.

- The container listens on port 8000 (or `PORT`, if the platform sets it) and
  runs gunicorn with 3 workers (`WEB_CONCURRENCY`).
- It runs as a non-root user (uid 1000).
- Migrations run at start-up. With more than one replica, set
  `RUN_MIGRATIONS=false` and run `python manage.py migrate` as a one-off job
  before each rollout, so replicas don't start migrating at the same moment.
- Static files are served by the app itself (WhiteNoise); no separate static
  file server is needed.
- Pass settings as environment variables or secrets, not a `.env` file.
- SQL Server or MySQL need their drivers in the image: build with
  `--build-arg DATABASE_DRIVERS="sqlserver"` (or `mysql`).

<a id="the-https-proxy"></a>
### Your own HTTPS proxy

Terminate TLS at a [reverse proxy](glossary.md#reverse-proxy) and forward to
the app with the `X-Forwarded-Proto` header. An nginx example:

```nginx
server {
    listen 443 ssl;
    server_name syllabus.example.edu;
    ssl_certificate     /etc/ssl/certs/syllabus.pem;
    ssl_certificate_key /etc/ssl/private/syllabus.key;
    client_max_body_size 25m;   # room for CV PDFs and schedule uploads

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

With `DJANGO_BEHIND_HTTPS_PROXY=true`, Syllabrary trusts that header, marks
its cookies secure and produces `https://` links. An LMS will only launch a
tool served over HTTPS.

## 4. Settings reference

This is the complete list of settings. Each one is an environment variable:
on a server they live in the `.env` file next to Syllabrary (the
[Linux guide's Appendix B](install/linux-docker.md#appendix-b-common-settings)
shows how to change one), and [`.env.example`](https://github.com/mrothlis/syllabrary/blob/main/.env.example)
lists every one with a short note. On a container platform, pass them as
environment variables or secrets. After a change, restart Syllabrary.

Branding, templates, departments and feature switches are set in the admin
pages instead ([sections 8 to 11](#8-brand-it)).

Settings marked **Connections page** below can also be changed by an
administrator on the [Connections page](connections.md) without a restart.
The value set there is stored in the database, wins over the environment
variable, and is recorded in the audit trail; **Go back to the server
setting** removes it. Addresses, folders, secrets and settings that could
weaken sign-in stay environment-only
([why](connections.md#read-only-settings)).

A few settings come with companion changes being merged alongside this
guide; they are listed here so there is one place to look.

### Core and web address

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | none | Required. Signs sessions and links. At least 32 random characters; with debug off the app refuses to start on a short key or the `.env.example` value. Keep it secret and stable; changing it signs everyone out. |
| `DJANGO_DEBUG` | `false` | `true` only on a developer laptop. Never in production. |
| `SYLLABRARY_ENVIRONMENT` | `production` | Which copy this is: `production`, `test` or `development`. Test and development copies show a banner on every page, send `X-Robots-Tag: noindex`, mark email subjects (`[Syllabrary TEST]`), and allow `manage.py prepare_test_copy`. See [Running Syllabrary](operations.md#dev-test-and-production). |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated hostnames the site answers to. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | none | Comma-separated origins allowed to submit forms, such as `https://syllabus.example.edu`. |
| `TIME_ZONE` | `UTC` | Your institution's time zone, as an IANA name such as `America/Chicago`, `Europe/London` or `Asia/Singapore`. |
| `SYLLABRARY_INSTITUTION_NAME` | none | Your institution's name, shown on every page. Used at start-up only while the site still says "Your Institution"; after that, change the name in the admin under **Site settings**. |
| `THEME_DIR` | none | Folder of page template overrides ([section 8](#deeper-changes-with-a-theme-folder)). |
| `SYLLABRARY_ENV_FILE` | `.env` next to the code | Read settings from this file instead. Set it to an empty value to read no file (settings come only from the environment). |
| `SYLLABRARY_STARTER_TEMPLATE` | `generic` | Which syllabus template to load on first start when there is none: `generic` (a neutral starter) or `false` (none). |

### Database

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite file `db.sqlite3` | Where the database is, written like a web address: `postgres://`, `mssql://` or `mysql://` `LOGIN:PASSWORD@SERVER:PORT/NAME`. See [Databases](install/databases.md). SQLite is for trials only. |
| `DATABASE_DRIVERS` | none | Docker image build only: extra drivers to include, `sqlserver` and/or `mysql`, and `oracle` for an [instructor directory](instructor-directory.md) in an Oracle database. |
| `POSTGRES_PASSWORD` | none | Used only by the bundled Docker Compose database, which refuses to start without it. Use a long random value (the helper script makes one); the app warns at start-up while it is still the example value `syllabrary`. |

### HTTPS and browser security

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_BEHIND_HTTPS_PROXY` | `false` | `true` when a TLS proxy is in front. |
| `TRUSTED_PROXY_COUNT` | `1` | How many reverse proxies in front of the app add to `X-Forwarded-For` (the bundled Caddy, nginx or IIS: `1`; one of those behind a cloud load balancer: `2`). With `DJANGO_BEHIND_HTTPS_PROXY=true`, used to find the visitor's real address for the audit trail and sign-in pauses. `0` ignores the header. |
| `DJANGO_SSL_REDIRECT` | `false` | `true` to redirect plain HTTP to HTTPS once every page is served over HTTPS. |
| `DJANGO_HSTS_SECONDS` | `0` | [HSTS](glossary.md#hsts): how long browsers refuse plain HTTP. Start at `3600`, then raise to `31536000` (a year) once everything works. |
| `DJANGO_HSTS_INCLUDE_SUBDOMAINS` | `false` | Extend HSTS to every subdomain. Turn on only if IT staff confirm every site under this hostname is HTTPS-only. |
| `DJANGO_HSTS_PRELOAD` | `false` | Allow browsers' built-in HSTS lists. Same caution. |
| `CSP_POLICY` | built-in | Replaces the [Content Security Policy](glossary.md#csp). Leave unset unless IT staff ask; see [security.md](security.md#browser-security-headers). |
| `CSP_REPORT_ONLY` | `false` | `true` makes browsers only report what the policy would block. |

### Sessions and sign-in limits

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_SESSION_HOURS` | `24` | Hours without activity before a sign-in ends. Under 20 hours counts as a time limit under WCAG 2.2.1, so shorten it only if information security requires. |
| `DJANGO_SESSION_BROWSER_CLOSE` | `false` | `true` also signs people out when they close the browser. |
| `LOGIN_MAX_FAILURES` | `10` | Failed sign-ins per username before sign-in for that username pauses. Applies to faculty and admin sign-in. `0` turns this limit off. |
| `LOGIN_MAX_FAILURES_PER_IP` | `50` | Failed sign-ins from one network address, for any usernames, before sign-in from that address pauses. Higher than the per-username limit because many people can share one institution address. `0` turns it off. |
| `LOGIN_LOCKOUT_MINUTES` | `15` | The longest pause. Pauses start at 1 minute and double each time, up to this. Counts are kept in the database and forgotten after a day without failures. `manage.py unlock_login USERNAME` ends a pause at once. |
| `TWO_FACTOR_REQUIRED` | `admins` | Who must give a six-digit code from an authenticator app after signing in with a username and password: `admins` (staff and superusers), `everyone`, or `off` (anyone may still turn it on for their own account). Single sign-on and LMS launches are never asked; require MFA in your identity provider. See [security.md](security.md#multi-factor-authentication). |

### Single sign-on

Off unless `SSO_PROTOCOL` is set. Each setting is explained, with examples,
in [single-sign-on.md](single-sign-on.md#every-sso-setting).

| Variable | Default | Purpose |
|---|---|---|
| `SSO_PROTOCOL` | none (off) | `saml` or `oidc`. |
| `SSO_BUTTON_LABEL` | `Sign in with your institutional account` | Text on the sign-in button. Connections page. |
| `SSO_ALLOWED_EMAIL_DOMAINS` | none | Only these email domains may sign in. Always set it. Connections page (superusers; can't be emptied there). |
| `SSO_ALLOW_ANY_DOMAIN` | `false` | With single sign-on turned on, the app refuses to start while `SSO_ALLOWED_EMAIL_DOMAINS` is empty, unless this is `true`. |
| `SSO_ALLOWED_GROUPS` | none | If set, only people in one of these groups may sign in. Connections page (superusers). |
| `SSO_ADMIN_GROUPS` | none | People in one of these groups become administrators. Connections page (superusers). |
| `SSO_AUTO_CREATE_USERS` | `true` | Create accounts for people who match no instructor or account. Connections page (superusers). |
| `SSO_LINK_SUPERUSERS` | `false` | Let single sign-on reach a superuser account with the same email. |
| `SSO_LINK_STAFF_BY_EMAIL` | `false` | Let a first sign-in through single sign-on connect to an existing administrator (staff) account with the same email. |
| `LOCAL_LOGIN` | `everyone` | `admins-only` keeps passwords for superusers only (needs SSO on). |
| `SSO_SAML_IDP_ENTITY_ID` | none | SAML: the single sign-on service's entity ID (required for SAML). |
| `SSO_SAML_IDP_METADATA_URL` | none | SAML: where to read its metadata. |
| `SSO_SAML_IDP_SSO_URL`, `SSO_SAML_IDP_CERT` (or `SSO_SAML_IDP_CERT_FILE`) | none | SAML: instead of a metadata URL, its sign-on URL and signing certificate. |
| `SSO_SAML_IDP_SLO_URL` | none | SAML: optional single logout URL. |
| `SSO_SAML_SP_ENTITY_ID` | the metadata URL | SAML: Syllabrary's own entity ID. |
| `SSO_SAML_SP_CERT`, `SSO_SAML_SP_KEY` (or `_FILE`) | none | SAML: Syllabrary's own certificate and key, for signed requests or encrypted assertions. |
| `SSO_SAML_WANT_ASSERTION_SIGNED` | `true` | SAML: require a signed assertion. |
| `SSO_SAML_WANT_MESSAGE_SIGNED` | `false` | SAML: require a signed response. |
| `SSO_SAML_WANT_ASSERTION_ENCRYPTED` | `false` | SAML: require encrypted assertions. |
| `SSO_SAML_ORGANIZATION_NAME`, `SSO_SAML_ORGANIZATION_URL`, `SSO_SAML_CONTACT_EMAIL` | none | SAML: shown in Syllabrary's metadata. |
| `SSO_OIDC_ISSUER` | none | OpenID Connect: the issuer URL (required for OIDC). |
| `SSO_OIDC_CLIENT_ID` | none | OpenID Connect: the client ID (required). |
| `SSO_OIDC_CLIENT_SECRET` (or `SSO_OIDC_CLIENT_SECRET_FILE`) | none | OpenID Connect: the client secret (required). |
| `SSO_OIDC_SCOPES` | `openid,email,profile` | OpenID Connect: scopes to ask for. |
| `SSO_OIDC_TOKEN_AUTH_METHOD` | the library's default | OpenID Connect: `client_secret_post` or `client_secret_basic`, only if your service requires one. |
| `SSO_OIDC_REQUIRE_EMAIL_VERIFIED` | `false` | OpenID Connect: refuse sign-ins that don't send `email_verified=true`. An explicit `false` is always refused. |
| `SSO_SECRET_EXPIRES` | unset | When the OIDC client secret or SAML signing certificate expires (`YYYY-MM-DD`). The Site check page and health alerts warn 30 days ahead, before sign-in breaks. `syllabrary.sh sso` asks for it. |
| `SSO_ATTR_UID`, `SSO_ATTR_EMAIL`, `SSO_ATTR_FIRST_NAME`, `SSO_ATTR_LAST_NAME`, `SSO_ATTR_FULL_NAME`, `SSO_ATTR_EMPLOYEE_ID`, `SSO_ATTR_GROUPS` | common names | Attribute or claim names to look for, only if your identity team uses names not in the defaults. Connections page (superusers), except `SSO_ATTR_UID`. |

### Course schedule

| Variable | Default | Purpose |
|---|---|---|
| `SIS_ADAPTER` | `csv` | Where the schedule comes from: `sql` (read-only views IT staff provide; recommended), `banner_ssb` (Banner 9 class search), `csv` (the fallback: files in `SIS_CSV_DIR` or uploaded by hand), or an installed plugin. (`ethos` is planned, not usable yet.) The default `csv` lets a new install start with uploads before a connection exists. |
| `SIS_DATABASE_URL` | none | `sql`: a read-only database account, written like `DATABASE_URL` (`oracle://`, `mssql://`, `postgres://`, `mysql://`). Secret. |
| `SIS_TERMS_QUERY` | `SELECT * FROM syllabrary_terms` | `sql`: the one `SELECT` that lists terms. |
| `SIS_SECTIONS_QUERY` | `SELECT * FROM syllabrary_sections` | `sql`: the one `SELECT` that lists sections. |
| `SIS_CSV_DIR` | none | `csv`: folder holding `terms.csv` and `sections.csv`. There is no default, so the bundled fictional sample is never loaded by accident (`setup_demo` uses it on purpose). |
| `SIS_SYNC_ENABLED` | `true` | `false` pauses the scheduled sync: `sync_sis` then changes nothing (`--force` syncs anyway, as does **Sync now** on the Connections page). Connections page. |
| `SIS_SYNC_TERMS` | none | Term codes, separated by commas, that `sync_sis` updates when run without `--term`. Empty: every term in the views or CSV files, or for Banner every term that has not ended. Connections page. |
| `SIS_SYNC_TIME` | none | The time your nightly sync is scheduled, as HH:MM in 24-hour time and in `TIME_ZONE` (for example `02:15`). Only for the **Schedule sync** page: it shows the next run and warns when one didn't happen. Syllabrary can't read cron or Task Scheduler, so without it the page guesses from the last two syncs. Leave it empty if the sync runs several times a day. Connections page (Scheduled jobs). |
| `BANNER_SSB_URL` | none | Banner 9 class search base URL, ending in `/StudentRegistrationSsb`. |
| `BANNER_SSB_DELAY` | `1.0` | Seconds between requests to Banner. Connections page (at least 0.5). |
| `BANNER_SSB_DESCRIPTIONS` | `false` | Also fetch catalog descriptions, one request per course. Connections page. |
| `BANNER_SSB_OUTCOMES` | `false` | Also fetch course learning outcomes from the class search's Syllabus tab, one request per course. Connections page. |
| `BANNER_SSB_SNAPSHOT_DIR` | none | Recommended. A folder where `download_banner` saves Banner's data, one term at a time; `sync_sis` then reads the saved copy instead of Banner. A download that stops is picked up where it stopped, and a failed one leaves the last complete copy in use. See [Banner 9 class search](#banner-9-class-search). |
| `BANNER_SSB_RETRIES` | `4` | How many times to try a Banner request again after a dropped connection, a timeout or a server error, waiting 5, 15, 30 and then 60 seconds. |
| `SIS_DESCRIPTION_REFRESH_DAYS` | `30` | Re-check a course's description after this many days. Connections page. |
| `SIS_DESCRIPTION_REFRESH_PER_RUN` | `50` | How many older descriptions to re-check per sync. Connections page. |
| `ETHOS_API_KEY`, `ETHOS_BASE_URL` | none; `https://integrate.elluciancloud.com` | For the planned Ethos adapter. |

### Instructor directory

The IT department's table of each instructor's SIS ID, email and sign-in ID, read
after every `sync_sis`. Optional; empty `INSTRUCTOR_DIRECTORY_SOURCE` turns it
off. Every step is in [instructor-directory.md](instructor-directory.md).

| Variable | Default | Purpose |
|---|---|---|
| `INSTRUCTOR_DIRECTORY_SOURCE` | none | `sql` (a read-only view; recommended), `json` or `csv` (a web address, or as a fallback a file IT replaces nightly), or an installed add-on. (Without one, you can still upload the directory as a CSV file on the Connections page, as a fallback.) |
| `INSTRUCTOR_DIRECTORY_ENABLED` | `true` | `false` stops the refresh after each `sync_sis`; the people already read stay. Connections page. |
| `INSTRUCTOR_DIRECTORY_LOCATION` | none | `csv`/`json`: a file path on the server or an `https://` address. |
| `INSTRUCTOR_DIRECTORY_AUTH_HEADER` | none | Sent as the `Authorization` header to an `https://` address. Secret. |
| `INSTRUCTOR_DIRECTORY_JSON_KEY` | none | `json`: the key the list is under, such as `data`. Connections page. |
| `INSTRUCTOR_DIRECTORY_DATABASE_URL` | none | `sql`: a read-only account, written like `DATABASE_URL` (`oracle://`, `mssql://`, `postgres://`, `mysql://`). Secret. |
| `INSTRUCTOR_DIRECTORY_QUERY` | `SELECT * FROM syllabrary_instructor_directory` | `sql`: the one `SELECT` to run. |
| `INSTRUCTOR_DIRECTORY_COLUMN_ID`, `INSTRUCTOR_DIRECTORY_COLUMN_EMAIL`, `INSTRUCTOR_DIRECTORY_COLUMN_SSO_ID`, `INSTRUCTOR_DIRECTORY_COLUMN_FIRST_NAME`, `INSTRUCTOR_DIRECTORY_COLUMN_LAST_NAME`, `INSTRUCTOR_DIRECTORY_COLUMN_NAME` | `instructor_id`, `email`, `sso_id`, `first_name`, `last_name`, `name` | The column holding each value, if IT's names differ. Connections page (ID, email and sign-in ID columns: superusers only). |
| `INSTRUCTOR_DIRECTORY_SSO_VALUE` | `uid` | Which single sign-on value the sign-in ID column holds: `uid`, `email`, `employee_id`, or an attribute or claim name. Connections page (superusers; the first three only). |
| `INSTRUCTOR_DIRECTORY_MATCH_BY_NAME` | `true` | Match by name when nothing better is available and the name is unique on both sides. Connections page (superusers). |
| `INSTRUCTOR_DIRECTORY_UPDATE_EMAILS` | `true` | Give matched instructors the directory's email. Connections page (superusers). |

### Department table

Which department and college own each subject or course, read after every
`sync_sis`. It only fills gaps: changes on the Departments page always win.
Every step is in [departments.md](departments.md).

| Variable | Default | Purpose |
|---|---|---|
| `DEPARTMENT_SOURCE` | `sis` | `sql` (a read-only view of IT's official table; recommended), `json` or `csv` (a web address, or as a fallback a file), `sis` (the SIS course catalog, such as Banner's class search), an installed add-on, or `off`. |
| `DEPARTMENT_SOURCE_LOCATION` | none | `csv`/`json`: a file path on the server or an `https://` address. |
| `DEPARTMENT_SOURCE_AUTH_HEADER` | none | Sent as the `Authorization` header to an `https://` address. Secret. |
| `DEPARTMENT_SOURCE_JSON_KEY` | none | `json`: the key the list is under, such as `data`. Connections page. |
| `DEPARTMENT_SOURCE_DATABASE_URL` | none | `sql`: a read-only account, written like `DATABASE_URL`. Secret. |
| `DEPARTMENT_SOURCE_QUERY` | `SELECT * FROM syllabrary_department_map` | `sql`: the one `SELECT` to run. |
| `DEPARTMENT_SOURCE_COLUMN_SUBJECT`, `DEPARTMENT_SOURCE_COLUMN_COURSE_NUMBER`, `DEPARTMENT_SOURCE_COLUMN_DEPARTMENT`, `DEPARTMENT_SOURCE_COLUMN_COLLEGE` | `subject`, `course_number`, `department`, `college` | The column holding each value, if IT's names differ. Connections page. |

### Logs and audit trail

| Variable | Default | Purpose |
|---|---|---|
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. |
| `LOG_FORMAT` | `text` | `json` writes one JSON object per line, for a log system (SIEM). |
| `LOG_FILE` | none | Also write logs to this file, rotating at 10 MB (keeps 10). Mainly for Windows installs. |
| `AUDIT_RETENTION_DAYS` | `0` | Days to keep the in-app audit trail; `0` keeps it forever. The nightly `prune_audit_log` job removes older events. Ask your records office what period applies. |

### Email and health alerts

See [Site check, email and health alerts](site-health.md#settings) for how
to set these up with your IT department.

| Variable | Default | Purpose |
|---|---|---|
| `EMAIL_HOST` | none | Your institution's mail relay (SMTP). Empty: Syllabrary sends no email. |
| `EMAIL_PORT` | `25` | The relay's port. |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | none | Only if the relay needs a login. |
| `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | `false` | STARTTLS (usually port 587) or implicit TLS (usually 465); never both. |
| `EMAIL_TIMEOUT` | `20` | Seconds to wait for the relay. |
| `EMAIL_BACKEND` | SMTP | Leave alone; the console backend prints emails to the log, for a test copy. |
| `DEFAULT_FROM_EMAIL` | none | The sender address IT approved. Connections page. |
| `HEALTH_ALERTS_ENABLED` | `true` | `false`: `check_health` still checks and records problems for the Site check page, but emails nobody. Connections page. |
| `ALERT_EMAILS` | superusers | Who gets health alerts, comma-separated. Empty: every active superuser with an email address. Connections page. |
| `ALERT_REPEAT_HOURS` | `24` | A problem that lasts is emailed again after this many hours. Connections page. |
| `SYLLABRARY_SITE_URL` | first allowed host | The site's address, such as `https://syllabus.example.edu`, for links in emails and the certificate check. |
| `BACKUP_MAX_AGE_HOURS` | `26` | Alert when the newest recorded backup is older. `0` when your database platform does the backups. Connections page (Scheduled jobs). |
| `BACKUP_OFFSITE_DEST` | unset | Where `syllabrary.sh backup` also copies each backup: a mounted folder (another disk, an SMB/NFS share) or an rclone remote such as `offsite:syllabrary-backups`. Unset, backups stay on the server only and the Site check page reminds you. |
| `CERT_WARN_DAYS` | `21` | Alert this many days before the HTTPS certificate expires. `0` turns the check off. Connections page (Scheduled jobs). |
| `SYLLABRARY_DOCS_URL` | this documentation site | Where the Site check page's help links go. |

### Running the app (Docker image and start-up)

| Variable | Default | Purpose |
|---|---|---|
| `RUN_MIGRATIONS` | `true` | Docker image only. `false` when several copies start together; run `python manage.py migrate` once per upgrade instead. |
| `WEB_CONCURRENCY` | `3` | Docker image only: how many gunicorn worker processes to run. |
| `PORT` | `8000` | Docker image only: the port the app listens on. Cloud platforms such as Cloud Run set it for you. |
| `SYLLABRARY_BUILD` | set in release images | The commit and date a published image was built from, shown on the Site check page and by `smoke_test`. Set by the release build; don't set it yourself. |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD`, `DJANGO_SUPERUSER_EMAIL` | none | If the username and password are set and that user doesn't exist, the first start creates it as an administrator. Used by the cloud guides; remove the password afterwards. |

### Docker Compose and the helper script

These are read by `docker-compose.yml` and `syllabrary.sh`, not by the app.
`sudo ./syllabrary.sh configure` writes the first four.

| Variable | Default | Purpose |
|---|---|---|
| `SITE_ADDRESS` | `localhost` | The web address, such as `syllabus.example.edu`, for the bundled Caddy HTTPS server. |
| `COMPOSE_PROFILES` | none | `https` also runs Caddy; empty means no Caddy. |
| `HTTPS_MODE` | `automatic` | Which Caddy setup to use: `automatic`, `own-certificate` or `test-certificate`. |
| `APP_PORT` | `127.0.0.1:8000` | Where the app listens on the server. `0.0.0.0:8000` lets another computer's web server reach it. |
| `SYLLABRARY_IMAGE` | `ghcr.io/mrothlis/syllabrary` (written by `configure`) | On a released version, run that release's published, signed image ([releases.md](releases.md)) instead of building one. Empty: build the image on the server. Ignored (the image is built) when `DATABASE_DRIVERS` is set. |
| `SYLLABRARY_TAG` | set by `syllabrary.sh` | The image tag Docker Compose runs: the release's version, or `local` for an image built on the server. Don't set it yourself. |
| `BACKUP_KEEP` | `14` | How many backups `syllabrary.sh backup` keeps. |
| `BACKUP_PASSPHRASE_FILE` | none (new installs: made by `configure`) | `syllabrary.sh` and `syllabrary-service.sh` only. A file holding a passphrase; backups are then encrypted with it. On a new install the helper makes the file and sets this for you; keep a copy of the passphrase off the server. |
| `AUTO_UPDATES` | `security` until `schedule-jobs` asks (it suggests `all`) | `syllabrary.sh` only. What the Sunday `update --auto` job installs: `all` (security patches, fix releases, and feature releases that have been out `AUTO_UPDATE_WAIT_DAYS` and have no "Upgrading" steps; never a new major version), `fixes` (security patches and fix releases), `security` (security patches of the installed version), or `off`. Each run backs up first, undoes itself if the smoke test fails, and emails administrators. See [operations.md](operations.md#automatic-updates). |
| `AUTO_UPDATE_WAIT_DAYS` | `7` | `syllabrary.sh` only. How many days a feature release must have been out before `AUTO_UPDATES=all` installs it, so problems other colleges find are fixed first. |

## 5. Connect your course schedule

Syllabrary reads terms, courses, sections, meeting times, rooms, credit hours,
dates and instructors from your student information system. It never edits
the SIS. Full details are in [sis-adapters.md](sis-adapters.md).

### Choose an adapter

Use a live connection: the nightly `sync_sis` then reads the SIS directly and
nobody exports or uploads anything. CSV files are the fallback.

| Your situation | Use | Notes |
|---|---|---|
| IT staff can create read-only views in the SIS database (Banner, Colleague, PeopleSoft, Jenzabar, Anthology Student and others) | `sql` (recommended) | Two views, `syllabrary_terms` and `syllabrary_sections`, and an account that reads only them. Request text and an example Banner view are in [sis-adapters.md](sis-adapters.md#read-only-database-views-sql). |
| Banner 9 with public class search open | `banner_ssb` | Reads the same public "Browse Classes" data a visitor sees; needs no database account. **Get written approval from whoever runs that Banner first.** |
| No direct connection possible (for example a hosted SIS with no database access) | `csv` (fallback) | A nightly export to a folder Syllabrary reads by itself, or files uploaded by hand. [sis-adapters.md](sis-adapters.md#where-to-find-each-value-in-your-sis) lists where each column usually comes from. |
| Your SIS has an API | write a plugin | A small Python package ([below](#write-your-own-adapter)). An `ethos` adapter for Ellucian Ethos is planned, not usable yet. |

### Read-only views

```ini
SIS_ADAPTER=sql
SIS_DATABASE_URL=oracle://syllabrary_ro:PASSWORD@db.example.edu:1521/PROD
```

The views have the columns listed in
[sis-adapters.md](sis-adapters.md#the-schedule-columns) (only `term_code`,
`crn`, `subject`, `course_number`, `section_number` and `title` are required
in the sections view). Install the database driver once (`oracle` for Banner;
see [instructor-directory.md](instructor-directory.md#step-3-put-the-settings-in-syllabrary)),
then:

```sh
python manage.py sync_sis --list-terms   # reads the terms view, saves nothing
python manage.py sync_sis                # reads both views and saves them
```

Schedule `sync_sis` nightly ([section 12](#12-scheduled-jobs)). Each sync
changes only the terms the terms view lists. **Sync now** on the
[Connections page](connections.md) also reads the views.

<a id="csv-files"></a>
### Fallback: CSV files

Use files only when no direct connection is possible, or while IT sets one up.

`terms.csv`:

```csv
code,name,start_date,end_date
2027SP,Spring 2027,2027-01-11,2027-05-07
```

`sections.csv`:

```csv
term_code,crn,subject,course_number,section_number,title,description,meeting_times,modality,instructor_ids,instructor_names,instructor_emails,credits,location,campus,start_date,end_date
2027SP,20001,ENGL,1101,01,English Composition I,A composition course...,MWF 9:00-9:50,In person,900000001,Alex Example,alex.example@example.edu,3,Sample Hall 101,Main Campus,2027-01-11,2027-05-07
```

- Only `term_code`, `crn`, `subject`, `course_number`, `section_number` and
  `title` are required; [sis-adapters.md](sis-adapters.md#the-csv-files) lists
  every column, its longest length and an example, including
  `learning_outcomes`, `course_title` (topics courses) and `crosslist_group`
  (cross-listed courses).
- Dates are written **YYYY-MM-DD**, for example `2027-01-11`.
- Term codes can be any text (`2027SP`, `2027-FA`; Banner uses `202702`).
  Fill in each term's `start_date`: terms are listed newest first by it.
- The **Import schedule** page (**Schedule sync**, then **Manual upload**, once a sync runs) has a template of each file to download.
- Separate several instructors with `;`, in the same order in all three
  instructor columns.
- Working examples are in [`sample_data/`](../sample_data).

For a scheduled export, set `SIS_ADAPTER=csv` and `SIS_CSV_DIR` to the folder
the export writes to, then run `python manage.py sync_sis` (and schedule it
nightly). Each sync changes only the terms listed in
`terms.csv`. If `sections.csv` leaves out more than a fifth of a term's
sections (or all of them), the sync keeps them listed and prints a warning;
run `python manage.py sync_sis --allow-drop` if they really were canceled.

<a id="upload-from-the-browser"></a>
### Upload a schedule from the browser (fallback)

An administrator can also upload the two CSV files at **Import schedule** in
the top menu: for a pilot before any connection exists, or a one-off fix. Once a sync runs by itself (see [Schedule sync page](#schedule-sync-page)),
the menu item becomes **Schedule sync**, and the upload is still there as
**Manual upload**, for a one-off correction. Only the terms in `terms.csv` are changed. Sections missing from a
new upload of their term are marked "no longer listed" (nothing is deleted),
unless that is more than a fifth of the term: then they are kept and you see a
warning, in case the export was cut short.

### Banner 9 class search

```ini
SIS_ADAPTER=banner_ssb
BANNER_SSB_URL=https://banner.example.edu/StudentRegistrationSsb
BANNER_SSB_DESCRIPTIONS=true
BANNER_SSB_OUTCOMES=true
BANNER_SSB_SNAPSHOT_DIR=/data/banner
SIS_SYNC_TERMS=202702,202708
```

With `BANNER_SSB_SNAPSHOT_DIR` set, each sync works in two steps: it first
**saves** Banner's answers as files, then **imports** from those files.

```sh
python manage.py sync_sis --list-terms            # the term codes Banner offers
python manage.py sync_sis --term 202702           # save the term (with progress), then import it
python manage.py sync_departments --term 202702   # departments from the catalog (sync_sis also does this)
```

After that, a plain `python manage.py sync_sis` refreshes every saved term (or
the terms in `SIS_SYNC_TERMS`) and imports them; schedule it nightly, or a few
times a day at most, outside registration rush. The two steps can also run
apart: `python manage.py download_banner --term 202702` only saves, and
`python manage.py sync_sis --no-download` only imports what is saved.

- The first download with descriptions and outcomes takes about 40 minutes per
  1,000 courses at the default pace; later ones keep fresh descriptions from
  the last download and take a minute or two.
- A dropped connection is tried again, up to `BANNER_SSB_RETRIES` times. If a
  download still fails, nothing is lost: the next run picks up where it
  stopped, and until then the sync keeps using the last complete copy.
  `download_banner --term CODE --fresh` starts a stopped download over.
- The folder holds only what anyone can see in Banner's Browse Classes. The
  copy before the latest is kept as `202702.previous`.

Without `BANNER_SSB_SNAPSHOT_DIR`, `sync_sis` reads Banner directly (one
step, with the same retries), and a download that fails saves nothing.

Banner's public search often shows an email for only some instructors; have
IT staff provide the [instructor directory](instructor-directory.md) (read
after every sync), or add them once with `import_instructor_emails`
([section 6](#6-faculty-accounts-and-sign-in)), before creating faculty logins.

### What a sync does

Each sync prints a summary such as
`2386 sections: 3 new, 12 changed, 1 no longer listed`.

- Changed meeting times, rooms, credits, dates, delivery method or
  instructors are updated and the section's *SIS changed* time is set.
- A section the SIS no longer lists (usually a canceled one) is kept with
  its syllabus but marked *not listed*, and left out of the compliance
  dashboard. If it returns, it is listed again.
- Course descriptions edited in the admin are never overwritten with a blank.

### Write your own adapter

Subclass `integrations.sis.base.SISAdapter`, implement `list_terms()` and
`list_sections(term_code)`, register it under the
`syllabrary.sis_adapters` entry point in your package's `pyproject.toml`,
install the package next to Syllabrary and set `SIS_ADAPTER` to its name.
See [sis-adapters.md](sis-adapters.md#writing-your-own-adapter).

### Import existing syllabi (optional)

For a first term, you can turn a folder of existing Word (`.docx`) and PDF
syllabi into drafts so faculty edit rather than start from scratch. Sync the
term and load the template first, then do a dry run and read its report:

```sh
python manage.py import_syllabi path/to/folder --term 202702 --report report.csv
python manage.py import_syllabi path/to/folder --term 202702 --owner admin --commit
```

Files are matched to sections by CRN in the file name, and text is sorted into
template sections by heading. Options, the report and the checks for private
data are in [importing.md](importing.md).

## 6. Faculty accounts and sign-in

Today there are three ways in:

| Who | How they sign in |
|---|---|
| Administrators | A local username and password (`createsuperuser`, or **Admin, Users**). |
| Faculty, before SSO | A local login created from the schedule: in **Admin, Instructors**, select instructors and choose **Create logins for selected instructors**. Passwords are shown once; send them through a channel your institution approves. Faculty can change theirs at **Change password**. After repeated failed attempts, sign-in for that username pauses for a while (see `LOGIN_MAX_FAILURES`). |
| Faculty, through the LMS | With LTI set up, an instructor's first launch asks them to sign in to Syllabrary once (single sign-on or a password) to connect their LMS account. After that they reach the editor from the **Edit your syllabus** button in their course. An LMS can instead be trusted to match by email; see [lms-lti.md](lms-lti.md#how-instructors-are-matched). |

Logins are named after the part of the email before the `@` (for example
`riley.doe`), so emails make accounts easier to recognize and are how single sign-on
matches people. If your schedule source has no emails, import them:

```sh
python manage.py import_instructor_emails emails.csv --dry-run
python manage.py import_instructor_emails emails.csv
```

The file has `external_id,name,email` columns; details are in
[instructor-emails.md](instructor-emails.md). Emails are shown publicly only if you turn on **Show instructor emails publicly** in Site settings.

**Single sign-on.** Set `SSO_PROTOCOL=saml` (Shibboleth/InCommon, ADFS,
Microsoft Entra ID, Okta, Google) or `SSO_PROTOCOL=oidc` (Entra ID, Okta,
Google, Keycloak) with your identity provider's details, and faculty sign in
with their institutional account. They're matched to the schedule through the
[instructor directory](instructor-directory.md) if IT staff provide one,
then by email, then by employee ID; administrators can come from a identity-provider group
(`SSO_ADMIN_GROUPS`); and `LOCAL_LOGIN=admins-only` leaves passwords only for
a break-glass superuser. Step-by-step setup, the request to send your identity
team and every setting are in [single-sign-on.md](single-sign-on.md).

## 7. Connect your LMS

There are two levels, and you can start with the first.

1. **Plain links, no setup.** Every section has a permanent address,
   `https://your-host/s/<term code>/<CRN>/`. Faculty copy it from **My
   syllabi** and paste it into their course as a web link. It always opens the
   current published syllabus, or a "not posted yet" page.
2. **LTI 1.3.** An LMS administrator registers Syllabrary once. Then one
   course-menu link opens the right syllabus in every course, students need
   no account, instructors get a one-click way into the editor, and Deep
   Linking lets instructors place syllabus links from the LMS's own content
   tools. It works with D2L Brightspace, Canvas, Moodle, Blackboard Learn and Sakai.

For LTI:

1. Sign in as an administrator and open **LMS setup** (`/lti/setup/`). Give
   the values on that page to your LMS administrator.
2. They register the tool and create a deployment. Step-by-step menus for
   Brightspace, Canvas, Moodle, Blackboard and Sakai are in [lms-lti.md](lms-lti.md).
3. Add what the LMS gives back under **Admin, LMS connections**: issuer, client
   ID, deployment IDs, OIDC auth URL and keyset URL.
4. Launch once from a test course. If your LMS course codes carry the term
   and CRN (common when Banner provisions the LMS), set a **mapping source**
   and **pattern** on the platform so every course links itself. If the code
   holds only the section ID (common in Canvas), also set a **term value** or
   a **fixed term code**; [lms-lti.md](lms-lti.md#mapping-recipes) has recipes
   for each LMS. Otherwise each instructor picks their sections once, on
   first launch.
5. Leave **Trust the LMS email address for linking** off unless your LMS
   administrator confirms LMS email addresses can't be changed by their
   owners or reused. With it off, each instructor signs in to Syllabrary once
   to connect their LMS account ([lms-lti.md](lms-lti.md#how-instructors-are-matched)).

You can rehearse all of this against the free saLTIre test platform before
involving your LMS team; see [lms-lti.md](lms-lti.md#testing-without-your-lms).

Instructor tools (the edit button, linking a course, Deep Linking) go only to
course roles the LMS sends: Instructor, Teaching Assistant, Content Developer
and course Administrator. Institution-wide and system roles get the student
view.

Syllabrary uses no grade, roster or other LTI services and stores no student
information from a launch, not even their IP address.

## 8. Brand it

### Site settings

In **Admin, Site settings**:

| Field | Notes |
|---|---|
| Institution name, Site title | Shown in the header, page titles and footer. |
| Logo upload, Logo URL and logo alt text | Upload a PNG, JPEG or WebP logo (up to 1 MB; stored in the database, SVG refused), or give the address of one on your web server or CDN. Alt text is required when a logo is set. |
| Favicon address | Optional. Your own browser tab icon; otherwise the Syllabrary icon is used. |
| Primary color | Header color, with a color picker that shows the contrast with white text. Choose a color with at least 4.5:1 contrast against white. |
| Help contact | Shown on the sign-in page under "Forgot your password?", and on the faculty **Help** page and printable quick start, such as an email address or help desk web address. |
| Footer text | For a contact line, a link to your accessibility statement, or a records notice. |
| Show instructor emails publicly | Off by default. When on, each instructor's email from the schedule appears next to their name on syllabi, on their instructor page and on the "not posted yet" page, and is filled into new "Instructor information" sections. When off, an email is shown only if the instructor turns it on in their CV. |
| Require review | Submitted syllabi wait for a reviewer before going public ([section 11](#11-optional-features)). |
| Faculty CVs, largest CV PDF | Turns on the optional CV feature ([section 11](#11-optional-features)). |
| Name for a section ID, section ID explanation | What students call the ID of one class section: `CRN` (the default, as in Banner), `Class Nbr`, `Section ID`... It replaces "CRN" on every page and in exports. The optional explanation appears under the search box. |
| Learning management system | Your institution LMS. Faculty then see only that LMS's steps for adding a syllabus link; **Other** shows every LMS. |

<a id="deeper-changes-with-a-theme-folder"></a>
### Deeper changes with a theme folder

Any page template can be replaced without forking the code. Set `THEME_DIR` to
a folder and put copies of the templates you want to change in it, at the same
relative path. For example, to change the public home page:

```text
/srv/syllabrary-theme/
└── syllabrary/
    └── browse.html      # copied from syllabrary/templates/syllabrary/browse.html
```

With Docker Compose, mount the folder into the container:

```yaml
  app:
    volumes:
      - /srv/syllabrary-theme:/theme:ro
    environment:
      THEME_DIR: /theme
```

Keep overrides small, start from the version you are running, and re-check
them after each upgrade. Keep the page structure (headings, labels, landmarks)
so the site stays accessible. The site-wide layout is `templates/base.html`;
override `base.html` in your theme folder to change the header or footer.

## 9. Build your syllabus template

A template is the ordered list of sections faculty fill in, one per step in
the editor. Manage it in **Admin, Syllabus templates**.

- **Start from the starter.** A new install loads the neutral **Starter
  syllabus template** (`python manage.py load_starter_template`): course
  information, instructor information, description, learning outcomes,
  materials, schedule, grading, attendance, academic integrity,
  accessibility, nondiscrimination and harassment, student support, use of AI,
  other course policies and changes to the syllabus. It holds no policy
  wording. Check it against your own requirements and add, rename or remove
  sections. See
  [templates.md](templates.md#the-starter-template).
- **Each section has**: a key (a stable identifier; don't change it once
  syllabi exist), a title, help text shown to faculty, a kind, and switches for
  **required**, **locked** and **public**.

| Kind | Faculty enter | Shown as |
|---|---|---|
| Formatted text | Text with a toolbar for headings, lists, links and tables | Formatted HTML |
| Institution policy statement | The same, usually locked | Formatted HTML |
| List | One item per line | A bulleted list |
| Required materials | Title, author, edition, ISBN per line | A bulleted list |
| Grading | Category and weight per line | A bulleted list |

- **Locked** sections show text you write (the boilerplate) on every syllabus;
  faculty can't change it. Use this for approved policy statements.
- **Required** sections must be filled in before a syllabus can be submitted.
  Locked text counts as filled in.
- **Public** off keeps a section out of the public page (faculty and admins
  still see it). Use it for anything not meant for the public library.
- Only one template is the default; new syllabi use it.

Everything faculty type, and any shared or boilerplate text, passes through an
allow-list sanitizer: headings, bold, italic, lists, links (`https`, `http`,
`mailto`) and tables survive; scripts, styles and images do not.

## 10. Colleges, departments, chairs and shared text

### Departments and chairs

Departments group subject prefixes (for example `ENGL, WRIT`), and can also
take single courses from other subjects. On Banner they are filled in from the
course catalog after every schedule sync; IT staff can provide an official
table instead. Manage them on the **Departments** page
(`/manage/departments/`, linked from **Get started**): place subjects that
have no department, move a subject or a single course, add, rename, merge,
retire and restore departments, upload a CSV, and see where your choices
differ from the official table. Every step is in
[departments.md](departments.md). This does three things:

- the compliance dashboard can group and filter by department;
- anyone listed as a chair gets a **Compliance** link that shows only their
  department's sections (they need a login, not admin rights);
- shared text can target the department and its college.

Choose chairs in **Admin, Departments**. Colleges or schools can be added on
the Departments page or under **Admin, Colleges and schools**.

### Shared sections

Shared sections add the same text to many syllabi without copying it into
each one. Add them in **Admin, Shared syllabus text**:

- **Scope**: the whole institution (leave college and department blank), one
  college, or one department.
- **Section**: the template section it goes into, by key.
- **Mode**:
  - **Locked**: shown on every syllabus in scope, above the instructor's own
    text, institution first, then college, then department. Editing it
    updates every syllabus at once: each published syllabus whose public text
    changes gets a new public version automatically.
  - **Editable**: starting text faculty can change. The most specific one
    wins (department over college over institution). It is copied in when a
    syllabus is started, so later edits don't change syllabi already begun.
- **Active**: turn it off to stop using it without deleting it.

Typical uses: an institution accessibility statement (locked, institution), a
college's writing center note (locked, college), a nursing clinical attendance
policy (locked, department), or a department's suggested attendance wording
(editable, department). See [templates.md](templates.md).

## 11. Optional features

### Review before publishing

Tick **Require review** in Site settings. Faculty then **Submit for review**
instead of **Publish**. A reviewer finds submitted syllabi in **Admin,
Syllabi** (filter by status), reads each one with **View on site** (staff can
see syllabi that aren't public yet), and uses the **Publish selected syllabi**
action. Changes to a syllabus that is already published wait the same way,
under the filter **Changes waiting for review**, while the current version
stays public. Leave it off to let faculty publish directly.

### Versions and the public archive

Always on. Each publish becomes a numbered version, and every version stays
public on the syllabus's **Version history** page with its date, the
instructor's note and what changed. The app never edits or deletes versions.
See [versions.md](versions.md).

### Faculty CVs

Tick **Faculty CVs** in Site settings, and optionally change the largest PDF
size (5 MB by default, up to 20 MB). Faculty then get a **My CV** page where
they fill in a structured CV, upload a PDF, or both, and choose whether it is
public. Public CVs appear on instructor pages next to their syllabi. Turning
the setting off hides every CV at once without deleting anything. Admins can
take one down from **Admin, Faculty CVs**. See [faculty-cvs.md](faculty-cvs.md).

### Compliance dashboard

Always on for administrators and chairs at **Compliance**. It shows, per term,
which sections have a published syllabus, a draft or none, with a CSV export
for follow-up. The export includes instructor emails, so keep it inside your
institution. See [compliance.md](compliance.md).

## 12. Scheduled jobs

On a Docker Compose install, `sudo ./syllabrary.sh schedule-jobs` sets up a
nightly backup, the hourly health check, weekly security patches and, if you want, a nightly sync, in `/etc/cron.d/syllabrary`
([installation guide, Part 14](install/linux-docker.md#part-14-schedule-nightly-backups-and-syncs)).
Otherwise run these from cron, a Kubernetes CronJob, or Windows Task
Scheduler. With Docker Compose, prefix each with `docker compose exec -T app`.

| Job | When | Command |
|---|---|---|
| Schedule sync | Nightly (views or a scheduled CSV export), or a few times a day at most (Banner) | `python manage.py sync_sis` (add `--term CODE` to limit terms). It also refreshes the [instructor directory](instructor-directory.md) and the [department table](departments.md), if set up. This is what keeps everything live; set it up as soon as the schedule connection works. |
| Health alerts | Hourly | `python manage.py check_health` ([Site check, email and health alerts](site-health.md#schedule-the-health-alerts-job)) |
| Audit clean-up | Nightly | `python manage.py prune_audit_log` (does nothing while `AUDIT_RETENTION_DAYS` is `0`) |
| Remove unused instructor records | Monthly, optional | `python manage.py prune_instructors` (`--dry-run` to count first) |
| Database backup | Nightly | Your usual tool, such as `pg_dump`, then `python manage.py record_backup` so Syllabrary knows ([Backups Syllabrary can see](site-health.md#backups-syllabrary-can-see)) |
| Security patches (Docker Compose) | Weekly | `syllabrary.sh update --patches-only`: the newest build of the installed release, with backup and automatic rollback ([Running Syllabrary](operations.md#keeping-it-patched)). On a container platform, redeploy the same version tag instead. |

The **Scheduled jobs** connection on the [Connections page](connections.md#scheduled-jobs)
lists these jobs, when each last reported in, and has **Check now** for
`check_health` (and **Sync now** when the sync is quick: database views, a saved Banner copy, or files on the server).

Whatever runs the sync, the **Schedule sync** page shows how each run went
(see below). Set `SIS_SYNC_TIME` to the time you chose, so the page can say
when the next sync runs and warn you when one doesn't.

A cron example on the Docker host:

```cron
15 2 * * * cd /srv/syllabrary && docker compose exec -T app python manage.py sync_sis >> /var/log/syllabrary-sync.log 2>&1
```

<a id="schedule-sync-page"></a>
### Schedule sync page

When the schedule comes in by itself (`SIS_ADAPTER` is `sql`, `banner_ssb` or
an add-on adapter, or `sync_sis` has run at least once from a CSV folder), the
**Import schedule** menu item becomes **Schedule sync**. It shows:

- when the last sync ran, and whether it worked, worked with warnings,
  failed (with the error), or never reported back (the server stopped it);
- when the next sync runs, from `SIS_SYNC_TIME`, or a guess from the last two
  syncs, and a warning when one is more than two hours late;
- for Banner with `BANNER_SSB_SNAPSHOT_DIR`, each saved term, when it was
  saved, and whether the last refresh from Banner worked;
- what changed: how many sections were new, changed and no longer listed,
  with a list of each (section, term, and for changes, what changed: meeting
  times, room, instructor and so on);
- the last 20 runs, including `download_banner` runs and manual uploads;
- the [instructor directory](instructor-directory.md), when one is set up:
  when it was last read and whether that worked, how many instructors
  teaching this term or later are matched to it, and how many need an
  administrator, with a link to the **Instructor directory** page;
- the [department table](departments.md): when it was last read (from the SIS
  catalog or IT's table) and whether that worked, how many subjects in the
  current schedule have no department, and how many choices differ from the
  table, with a link to the **Departments** page;
- **Manual upload**, a link to the CSV upload page.

Each `sync_sis` run is also in the audit trail as `schedule.synced`, each
`download_banner` run as `schedule.downloaded`, and each upload as
`schedule.imported`. The newest 200 runs are kept.

## 13. Backups, upgrades and monitoring

### Backups

On a Docker Compose install, `sudo ./syllabrary.sh backup` and `restore` do
this for you ([installation guide, Part 15](install/linux-docker.md#part-15-backups-and-restoring)).

Everything lives in the database: syllabi and every published version of
them, settings, templates, CV PDFs and the LTI signing key. Back it up like any production database and test a
restore. Because the backups hold the LTI private key and faculty CVs,
protect them accordingly: set `BACKUP_PASSPHRASE_FILE` so `syllabrary.sh`
encrypts them (AES-256), or keep them on encrypted, access-controlled storage.
See [security.md](security.md#backups).

```sh
docker compose exec -T db pg_dump -U syllabrary syllabrary | gzip > syllabrary-$(date +%F).sql.gz
```

### Upgrades

On a Docker Compose install, `sudo ./syllabrary.sh update` does all of this:
it backs up (and stops if the backup fails), moves to the newest released
version (`--to vX.Y.Z` picks one), starts it, runs `manage.py smoke_test`,
and rolls back to the old version and the pre-update database by itself if
anything fails. `sudo ./syllabrary.sh rollback` undoes the last update later.
The Linux service helper does the same. See
[Running Syllabrary](operations.md#updating-and-going-back) for every
install path, and try each update on a test copy first.

By hand, or on your own container platform:

1. Read the release notes and back up the database.
2. Get the new version: the release image `ghcr.io/mrothlis/syllabrary:X.Y.Z`
   ([releases.md](releases.md)), or `git fetch --tags` and
   `git checkout vX.Y.Z` to build your own.
3. Start it. Migrations run automatically at start-up (or run
   `python manage.py migrate` once, with `RUN_MIGRATIONS=false`).
4. Run `python manage.py smoke_test --url https://your-site` and check
   it passes.
5. To go back, run the old version again **and** restore the backup from
   step 1: database changes only move forward.
6. If you use a theme folder, compare your overrides with the new templates.

Django 5.2 is a long-term-support release with security fixes into 2028.

### Monitoring

- Gunicorn writes an access log to the container's standard output
  (`docker compose logs app`), and the app writes its own log and the audit
  trail (sign-ins, publishing, admin changes) there too. `LOG_FORMAT=json`
  suits a log system. See [security.md](security.md#logs-and-the-audit-trail).
- `/healthz` answers `ok` when the app and its database work. The Docker
  image's built-in health check uses it.
- Watch the nightly `sync_sis` output; a failure usually means the SIS
  database refused the account or a view changed, Banner's pages changed, or
  (with the CSV fallback) the export is missing.
- A simple uptime check on the home page is enough to know the site is up.
- The **Site check** page (`/manage/site-check/`) shows green, yellow or red
  for each setting and job, and the hourly `check_health` job emails
  administrators when a sync or backup fails, the certificate is about to
  expire, a database update is waiting, or the audit trail was altered. See
  [Site check, email and health alerts](site-health.md).
- Each term, the **Start a new term** page (`/manage/new-term/`) walks
  through the term's set-up. See [Start a new term](new-term.md).

## 14. Security and privacy checklist

- [ ] `DJANGO_DEBUG=false` and a unique, secret `DJANGO_SECRET_KEY`.
- [ ] Served only over HTTPS, with `DJANGO_BEHIND_HTTPS_PROXY=true`, then `DJANGO_SSL_REDIRECT=true` and HSTS (`DJANGO_HSTS_SECONDS`, starting small).
- [ ] `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` list only your hostname.
- [ ] Database not reachable from the internet; strong database password.
- [ ] Only course schedule data loaded; no student records, ever.
- [ ] Admin accounts limited to the people who need them; chairs are not staff.
- [ ] The compliance CSV export (which holds instructor emails) stays inside the institution.
- [ ] Backups encrypted (`BACKUP_PASSPHRASE_FILE`) or access-controlled, since they hold the LTI key and CVs.
- [ ] Logs, including the audit trail, kept where IT staff keep server logs.
- [ ] Someone watches the repository's releases and security advisories (**Watch**, **Custom**), and security patches install weekly ([Running Syllabrary](operations.md#keeping-it-patched)).
- [ ] Banner class search use approved in writing by whoever runs Banner.
- [ ] Database accounts for the schedule, directory and department views can read only those views.
- [ ] Your institution's software, security and accessibility reviews completed.

Public pages show course information, instructor names and the syllabus. They
never show instructor emails unless a faculty member chooses to on their CV,
and never show SIS person IDs.

## 15. Go-live checklist

- [ ] Production install on HTTPS at its final address.
- [ ] Site settings: name, title, logo and alt text, color, footer.
- [ ] Template reviewed; approved policy text added and locked.
- [ ] Departments and colleges checked on the Departments page (no subject without a department); chairs entered.
- [ ] Shared sections entered and checked on a sample syllabus.
- [ ] Schedule connected live (read-only views or Banner class search, not hand uploads); current and next terms synced; nightly sync scheduled.
- [ ] Instructor directory and department table read live from IT's views (or web addresses), if you use them.
- [ ] Instructor emails complete; faculty logins created or LMS sign-in working.
- [ ] LMS: plain links announced to faculty, or LTI registered and tested in a pilot course.
- [ ] Decision made on review before publishing and on faculty CVs.
- [ ] Backups running and a restore tested.
- [ ] Weekly security patches scheduled (or a monthly redeploy on a container platform), and someone watches the repository's releases and security advisories.
- [ ] A test copy (`SYLLABRARY_ENVIRONMENT=test`) for trying updates first, refreshed from production with `prepare_test_copy`.
- [ ] `manage.py smoke_test` passes on the production site.
- [ ] Email set up, a test email received, and the hourly `check_health` job scheduled.
- [ ] Nothing red on the **Site check** page.
- [ ] A short faculty how-to sent out (the [feature guide](feature-guide.md) has screenshots you can reuse).

## 16. Troubleshooting

The [installation guide's troubleshooting part](install/linux-docker.md#part-18-troubleshooting)
covers server, HTTPS and start-up problems step by step. In short:

| Symptom | Likely cause and fix |
|---|---|
| Start-up error "Set DJANGO_SECRET_KEY" | Set it in `.env` or the environment. |
| Start-up error "DJANGO_SECRET_KEY is the example value or too short" | Generate a new one: `python -c "import secrets; print(secrets.token_urlsafe(50))"`. |
| Someone can't sign in even with the right password | Sign-in pauses for a username, or a network address, after repeated failures (`LOGIN_MAX_FAILURES`, `LOGIN_MAX_FAILURES_PER_IP`, `LOGIN_LOCKOUT_MINUTES`). Wait a few minutes, then try again, or end the pause with `python manage.py unlock_login USERNAME` (Docker: `sudo ./syllabrary.sh manage unlock_login USERNAME`). |
| "Bad Request (400)" | The hostname isn't in `DJANGO_ALLOWED_HOSTS`. |
| "CSRF verification failed" when submitting a form | Add your `https://` origin to `DJANGO_CSRF_TRUSTED_ORIGINS` and set `DJANGO_BEHIND_HTTPS_PROXY=true`. |
| Links come out as `http://` behind the proxy | The proxy isn't sending `X-Forwarded-Proto: https`, or the proxy setting is off. |
| A faculty member sees no sections under **Start a syllabus** | They aren't linked to an instructor record, or the schedule doesn't list them. Check **Admin, Instructors**. |
| The LMS shows an error on launch | Compare issuer, client ID, deployment ID and URLs under **Admin, LMS connections** with the LMS registration. |
| A course in the LMS shows "not linked" | Set a mapping pattern on the platform, or have the instructor launch once and pick sections. |
| A Banner sync fails | Check the `sync_sis` output; Banner may have changed its pages. The schedule stays as the last good sync left it; upload CSV files as a stopgap if something must change first. |
| Chairs can't see **Compliance** | They must be listed as a chair on a department and signed in. |

Questions and bug reports: open an issue on the project's GitHub repository.
