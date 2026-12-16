# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/): a change in the first number
needs action from whoever runs Syllabrary, so read those notes before upgrading.

## [Unreleased]

### Upgrading

- **Administrators will be asked to set up two-factor sign-in** the next
  time they sign in with a username and password: scan a QR code with an
  authenticator app, type one code, save the recovery codes (about two
  minutes). Tell them before you update. To turn it off, set
  `TWO_FACTOR_REQUIRED=off` (not recommended). Single sign-on is not affected.
- On a Docker install, run `sudo ./syllabrary.sh schedule-jobs` once after
  updating to choose **automatic updates** (it suggests `all`). Until then
  the Sunday job keeps installing security patches only, as before.

### Added

- **Offsite backup copies**: set `BACKUP_OFFSITE_DEST` (a mounted folder or
  an rclone remote; `schedule-jobs` asks) and every backup is copied there
  as it is made. The Site check page and health alerts say when a copy
  fails or stops arriving. Works on the Linux service install too.
- **Monthly backup restore test**: `sudo ./syllabrary.sh verify-backup`
  restores the newest backup into a scratch database and checks it, without
  touching the real one; `schedule-jobs` runs it monthly, and a failed test
  is emailed. Run `schedule-jobs` once after updating to add the job. The
  Linux service install gets the same command and a monthly systemd timer.
- **Single sign-on wizard**: `sudo ./syllabrary.sh sso` (Linux service:
  `syllabrary-service.sh sso`) sets up Microsoft Entra ID or any OpenID
  Connect provider: it prints what to register, asks for the tenant, client
  ID and secret, writes the settings, restarts and says how to test.
- **SSO secret expiry warning**: set `SSO_SECRET_EXPIRES` (the wizard asks)
  and the Site check page warns 30 days before the client secret or SAML
  certificate runs out — before sign-in breaks, not after.
- **Support bundle**: `sudo ./syllabrary.sh support-bundle` collects
  versions, container state, recent logs and health results, with every
  secret redacted, into one file to attach when asking for help. Also on
  the Linux service (`syllabrary-service.sh support-bundle`) and Windows
  IIS (`deploy\windows\support-bundle.ps1`) installs.
- **Server-move runbook** ([docs/install/server-move.md](docs/install/server-move.md)):
  the tested path for moving to a new server, exercised end to end in CI
  along with `verify-backup` and `/healthz`.
- **Guided setup**: `sudo ./syllabrary.sh setup` installs Docker, asks the
  setup questions, starts Syllabrary, creates the first administrator, sets
  up email alerts with a test email, schedules backups, health checks and
  automatic updates, and checks everything, in about 15 minutes. Safe to run
  again.
- **Automatic updates** on Linux with Docker: the Sunday job
  (`syllabrary.sh update --auto`) installs what `AUTO_UPDATES` allows: `all`
  (security patches, fix releases, and feature releases once they have been
  out `AUTO_UPDATE_WAIT_DAYS`, 7 days), `fixes`, `security` or `off`. It never
  installs a new major version or a release whose notes have "Upgrading"
  steps, and never skips past one. Every install backs up first, runs the
  smoke test and rolls back by itself, and administrators get an **update
  report** email. `manage.py record_update` records each run.
- **Two-factor sign-in** for username-and-password sign-ins: six-digit codes
  from any authenticator app (RFC 6238), with ten single-use recovery codes.
  `TWO_FACTOR_REQUIRED` is `admins` (the default), `everyone` or `off`;
  anyone can turn it on for their own account. Five wrong codes in a row
  pause the account's codes, longer each time (`unlock_login` ends it). Reset someone in **Admin, People, Two-factor sign-in** or with
  `manage.py reset_two_factor USERNAME`. All of it is in the audit trail.
- **Site health on the admin home page**: one line saying all is good or how
  many things need a look, linking to Site check. Site check has a new
  **Updates** line: the last update run, the setting and the newest release.
- **Deploy to Azure**: a template (`deploy/azure/azuredeploy.json`) and
  button that set up Azure Container Apps, Azure Database for PostgreSQL,
  the health, audit clean-up and sync jobs, and a weekly job that restarts
  on the newest patched build. No server to run. Not yet deployed on a real
  subscription.
- **The IT kit** (`docs/it-kit/`): a change request for term updates, the
  security questionnaire answers (HECVAT Lite areas) as a spreadsheet, a
  yearly restore test, an alert card saying what each email means, and a
  first-week checklist.
- CI runs the Linux-without-Docker install end to end on a systemd server,
  including an update that fails and rolls itself back with data kept, a
  good update and a manual rollback. The browser checks now go through
  two-factor setup and sign-in.
- OpenSSF Scorecard checks the project's security practices every week and
  shows the score on the README.

### Changed

- `schedule-jobs` asks how to keep Syllabrary up to date (`all`, `fixes`,
  `security`, `off`) instead of yes or no to weekly patches, and writes
  `AUTO_UPDATES`. `--with-patches` and `--without-patches` still work
  (`security` and `off`); `--updates MODE` is new.
- The `segno` library (pure Python, no other dependencies) draws the QR
  code for two-factor setup.

## [0.9.1-alpha] - 2026-12-16

### Upgrading

- On a Docker install, run `./syllabrary.sh update` as usual. Then run
  `./syllabrary.sh configure` once more (it keeps your answers) to add
  `SYLLABRARY_ENVIRONMENT` and `SYLLABRARY_IMAGE`, so later updates use the
  signed published image, and `./syllabrary.sh schedule-jobs` to add the
  weekly patch update. Without these steps everything keeps working as
  before: the site counts as production and the image is built on the
  server.
- No database changes beyond the usual `migrate` that `update` runs.

### Added

- `SIS_ADAPTER=sql`: read the class schedule live from two read-only views
  in the SIS database (`syllabrary_terms`, `syllabrary_sections`), with
  `SIS_DATABASE_URL`, `SIS_TERMS_QUERY` and `SIS_SECTIONS_QUERY`. Works with
  any SIS campus IT can query; **Sync now** on the Connections page reads
  them. The guide has a request for IT and an example Banner view (untested
  on a live Banner).
- **Signed release images.** Each release tag is built by GitHub Actions,
  smoke-tested, scanned for vulnerabilities (Grype; fails on any fixable
  high or critical problem), published to `ghcr.io/mrothlis/syllabrary`,
  signed with Sigstore cosign and given a build provenance attestation, with
  SBOMs (SPDX for the image, CycloneDX for the Python packages) attached to
  the GitHub release. The newest release is rebuilt every Monday with the
  newest operating system fixes. See `docs/releases.md`.
- **Updates that roll back by themselves.** `syllabrary.sh update` (and
  `syllabrary-service.sh update`) now always back up first, run a smoke test
  after starting the new version, and if anything fails put back the old
  version and the pre-update database automatically. New `rollback` command
  undoes the last update later; new `smoke-test` command.
- **Weekly security patches**: `syllabrary.sh update --patches-only`
  installs the newest build of the release you run (or rebuilds a locally
  built image with fresh OS packages), backing up first and going back if
  the smoke test fails. `schedule-jobs` offers to run it every Sunday.
- `manage.py smoke_test`: checks a running site (health, database updates,
  home page and security header, stylesheet, sign-in page, admin requires
  sign-in). The Windows installer runs it at the end.
- `SYLLABRARY_ENVIRONMENT` (`production`, `test` or `development`): test
  and development copies show a banner on every page, send
  `X-Robots-Tag: noindex`, and mark email subjects. The Site check page has
  a new **Version and environment** item. `configure` asks which copy this is.
- `manage.py prepare_test_copy [--anonymize]`: makes a restored copy of
  production safe to use as a test site (refuses to run in production).
- New docs: `docs/for-it-leaders.md` (responsibility matrix, effort, security
  posture, continuity risk, what is untested), `docs/operations.md`
  (environments, updates and rollback, patching, maintenance calendar) and
  `docs/releases.md`. `SECURITY.md` now has a supported-versions table and
  fix timelines.

### Changed

- Docker Compose installs on a released version now run the release's
  published image instead of building one on the server (`SYLLABRARY_IMAGE`
  in `.env`, written by `configure`; it falls back to building if the image
  can't be downloaded, and always builds with `DATABASE_DRIVERS`). The app
  container's filesystem is now read-only, with an in-memory `/tmp`.
- CI scans the Docker image it builds for vulnerabilities.
- Restoring a backup now empties the database first, so going back to an
  older backup after an update doesn't leave the newer version's tables
  behind.
- `update` picks the newest release correctly when there are pre-releases
  (`v1.0.0` is newer than `v1.0.0-alpha`).

- Documentation and the app now lead with live connections (read-only
  views, Banner class search, web addresses) refreshed by the nightly sync,
  and present CSV files, nightly or uploaded, as the fallback. Get started's
  schedule step is now "Connect the course schedule"; upload boxes on the
  Connections and Departments pages are labeled as fallbacks;
  `syllabrary.sh check` notes when the schedule isn't connected live.
- Status pages name a database view's kind in words ("an Oracle database
  view") instead of the driver name.
- The guide screenshots' fictional campus now connects through database
  views.
- **Action needed if you never set `TIME_ZONE`:** the default is now `UTC`
  instead of `America/New_York`. Set `TIME_ZONE` to your institution's time
  zone (the Site check page warns while it is unset). The installers now
  suggest the server's own time zone.
- The starter template's "Nondiscrimination and Title IX" section is now
  "Nondiscrimination and harassment", with Title IX given as a United States
  example in its help text. Existing templates keep their wording unless you
  run `load_starter_template --reset`.
- Documentation no longer assumes a particular country, state or university
  system: privacy is described for FERPA, the GDPR and similar laws, the
  security questionnaire appendix serves the HECVAT and others, and spelling
  is consistently American English.
- The app and documentation no longer say "campus": "campus sign-in" is now
  "single sign-on", "campus IT" is "IT staff" or "your IT department", and
  "campus account" is "institutional account". The default sign-in button
  label is now "Sign in with your institutional account" (set
  `SSO_BUTTON_LABEL` to keep your own). Single sign-on addresses
  (`/sso/saml/campus/...`, `/sso/oidc/campus/...`) are unchanged, so
  identity provider registrations keep working.

### Removed

- The optional University System of Georgia template
  (`load_usg_template`, `SYLLABRARY_STARTER_TEMPLATE=usg`) and the
  Core IMPACTS heading in the syllabus importer. Templates already loaded
  are not changed. Use the neutral starter template and adapt it in the
  admin.

## [0.9.0-alpha] - 2026-12-10

First public release, as an alpha: expect rough edges, and expect settings
and database changes before 1.0. Earlier development happened in a private
repository; this release starts the public history.

### Included

Faculty editor with shared and locked sections, public library and version
archive, Banner 9 class search and CSV schedule sync, learning outcomes and
catalog descriptions, instructor email import, compliance dashboard with
chair access, faculty CVs, LTI 1.3 with Deep Linking, importer for Word and
PDF syllabi, campus single sign-on (SAML 2.0 and OpenID Connect), and
install guides for Linux, Windows/IIS, Azure, AWS and Google Cloud with
PostgreSQL (tested on every change), SQL Server or MySQL (full test suite
run by hand on SQL Server 2022 and MySQL 8.4).

### Added
- **Departments page** for administrators (`/manage/departments/`, linked
  from Get started, Schedule sync, Site check and the compliance dashboard):
  every department with its college, subjects, single courses, chairs and
  current sections; place **subjects that need a department**; move a subject
  or **a single course** to another department; add, rename, merge, retire
  and restore departments; upload a CSV; and see where a choice differs from
  the official table. The compliance dashboard, chairs, department and
  college editors, the Sharing page and department and college shared text
  all follow the mapping at once. Every change is audited
  (`department.*`, `departments.refreshed`). See
  [docs/departments.md](docs/departments.md).
- **Department table** (`DEPARTMENT_SOURCE`): read after every `sync_sis`
  (skip with `--no-departments`) and by `sync_departments`. The default,
  `sis`, reads the SIS course catalog (Banner class search) as before; campus
  IT can instead provide a read-only database view, CSV or JSON
  (`csv`, `json`, `sql`, with `DEPARTMENT_SOURCE_*` settings). It only fills
  gaps: nothing placed by an administrator is moved back. A table with one
  row per course places each subject by most courses, and the rest as
  single-course exceptions. Migration 0019 (run `migrate`).
- **Site check** and the **Start a new term** checklist list subjects in the
  schedule that have no department.
- **Connections** page (menu: Connections, `/manage/connections/`) for
  superusers and administrators with the new "Can see and manage
  connections" permission: every connection (class schedule, instructor
  directory, departments, campus sign-in, LMS, email, scheduled jobs) with
  its status, last run and last error; **Sync now**, **Refresh now**,
  **Check now** and a test email where that is quick and safe; CSV upload
  of the schedule and of the instructor directory (now possible without a
  server-side source); and settings that can be changed without a restart.
  A change is stored in the new `ConnectionSetting` table (migration 0019),
  wins over the environment variable, can be undone, and is audited
  (`connection.setting_changed`, `connection.setting_reset`,
  `connection.run`, `connection.upload`). Secrets are only ever shown as
  set or not set; addresses, folders and sign-in safety settings stay
  server-only; sign-in settings need a superuser. Each LTI connection can be
  turned on or off and its course mapping changed there.
  See [docs/connections.md](docs/connections.md).
- **Data map** (Connections, Open the data map): a picture of which outside
  system feeds which Syllabrary record, and field-by-field tables (CSV
  columns or Banner fields, directory columns, sign-in attributes, LMS
  launch values, alert email) with links to the setting behind each row,
  plus a CSV download. Server-drawn SVG, keyboard operable, no JavaScript.
- On/off switches: `SIS_SYNC_ENABLED` (a paused `sync_sis` changes nothing;
  `--force` syncs anyway), `INSTRUCTOR_DIRECTORY_ENABLED` and
  `HEALTH_ALERTS_ENABLED`. `sync_sis --by NAME` records who started a run.
- **Site check** page (menu: Site check) for administrators: green, yellow
  or red for debug mode, the secret key, allowed addresses, HTTPS, HSTS, the
  HTTPS certificate's expiry, single sign-on, the schedule sync, email, the
  health alerts job, backups, the audit trail, the time zone, pending
  database updates, the database and shared text. Each item links to how to
  fix it ([docs/site-health.md](docs/site-health.md)), and a button sends a
  test email.
- **Health alerts**: `manage.py check_health`, run hourly, emails
  administrators when a schedule sync fails or is overdue, a backup is
  missed, the certificate is about to expire, a database update is waiting,
  or the audit trail fails verification (checked once a day). Each problem
  is emailed once, again every `ALERT_REPEAT_HOURS`, and when fixed.
  Scheduled by `syllabrary.sh schedule-jobs` and the Linux service's new
  `syllabrary-health.timer`; the Windows and cloud guides add a task or job.
- **Outgoing email** through a campus mail relay: `EMAIL_HOST`, `EMAIL_PORT`,
  `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL`,
  `DEFAULT_FROM_EMAIL`, `ALERT_EMAILS` and `SYLLABRARY_SITE_URL`;
  `manage.py send_test_email`. Off until `EMAIL_HOST` is set.
- `manage.py record_backup`, run by the bundled backup commands, so
  Syllabrary knows when the last backup finished (`BACKUP_MAX_AGE_HOURS`).
- **Start a new term** checklist (from Get started): the term's schedule,
  dates, template, shared text, instructor logins, a note to faculty with a
  downloadable instructor list, and progress, each with its live status;
  by-hand steps are marked done per term ([docs/new-term.md](docs/new-term.md)).
- Admin: an instructor "login" filter, and a read-only Health alerts list.

- Instructor directory: campus IT provides a table of each instructor's SIS
  ID, email and the ID campus sign-in sends, as a CSV file, a CSV or JSON web
  address, or a read-only database view (Oracle/Banner, SQL Server,
  PostgreSQL, MySQL). Read after every `sync_sis` (or by `sync_directory`),
  matched to the schedule's instructors by ID, then email, then a unique name,
  with an **Instructor directory** page for the rest. Campus sign-in uses it
  to find each person's courses. Status on the Schedule sync page; every
  refresh and choice in the audit trail. See docs/instructor-directory.md.
  Needs `migrate` (0017).
- **Copy a whole term.** One action on **My syllabi** copies all of an
  instructor's syllabi from one term into their sections in another. A
  preview lists every new draft (matched by course, and by delivery mode when
  there were several versions), the sections skipped because they already
  have a syllabus, and courses with no earlier syllabus. One syllabus per
  course by default, or one per section. Each copy is a draft; the results
  page links to each. Audit event `syllabus.bulk_copied`.
- **Help for faculty.** A **Help** page (`/help/`, in the menu, public) with
  short "How do I…" answers on starting, copying, sharing, publishing,
  revising, version history, LMS links and CVs, worded to match the site's
  settings (review on or off, sharing, CVs, the help contact). Every faculty
  page has a **How do I…** panel with the questions that fit it.
- **Faculty quick start** (`/help/quick-start/`): one printable page with
  the six steps, the site's own address and help contact, and a
  **Print or save as PDF** button. A sample PDF is in
  `docs/faculty-quick-start.pdf`.
- **Schedule sync** page. When the schedule comes in automatically (Banner,
  an add-on adapter, or a nightly CSV sync), it replaces **Import schedule**
  in the menu and shows when the last sync ran, whether it worked (or the
  error), when the next one is due (`SIS_SYNC_TIME`, or a guess from the last
  two) with a warning when one is missed, when each Banner term was last
  saved, which sections were new, changed (and what changed) or no longer
  listed, and the last 20 runs. CSV upload stays as **Manual upload**. Every
  `sync_sis`, `download_banner` and upload is recorded, and syncs and
  downloads are in the audit trail (`schedule.synced`,
  `schedule.downloaded`).
- Saved Banner data: with `BANNER_SSB_SNAPSHOT_DIR` set, each `sync_sis`
  first saves Banner's class search answers as files, one term at a time,
  then imports from them. A download that stops is picked up where it
  stopped, a failed one leaves the last complete copy in use, and fresh
  descriptions and outcomes are kept from the last download. New
  `download_banner` command (save only) and `sync_sis --no-download`
  (import only). Departments come from the saved course catalog too.
- Banner requests are tried again after a dropped connection, a timeout or
  a server error (`BANNER_SSB_RETRIES`, default 4), and Banner syncs print
  their progress.
- Guide: trying Syllabrary on a Windows 10 or 11 PC without Docker or IIS.
- Automated test of the Windows IIS install: on fresh Windows Server 2022
  and 2025 machines it follows docs/install/windows-iis.md (IIS,
  HttpPlatformHandler, Python from python.org, `install.ps1` with SQL Server
  Express and with SQLite), checks the site through IIS, runs an update and
  removes it. Runs weekly and when the Windows files change.
- Container test (`tests/container/smoke.sh`, run in CI): the Docker image
  run the way Google Cloud Run (`PORT=8080`), Azure Container Apps and AWS ECS
  run it, plus a read-only file system and a random non-root user ID.
- `install.ps1 -HostName ... -DatabaseUrl ... -TimeZone ...` installs on
  Windows without questions.
- Site setting **Show instructor emails publicly** (off by default): shows
  each instructor's schedule email on their syllabi, instructor page and "not
  posted yet" page, and fills it into new "Instructor information" sections.
- Syllabrary's own logo, browser tab icon, phone home-screen icon and a
  picture for link previews (all in `syllabrary/static/syllabrary/brand/`).
  An institution's own logo and favicon, set in Site settings, are shown
  instead where they apply. "Powered by Syllabrary" links to the project.
- Site settings: upload a logo (PNG, JPEG or WebP, up to 1 MB; SVG is
  refused), a favicon address, and a **help contact** shown on the sign-in
  page under "Forgot your password?". The header color has a color picker
  that shows its contrast with white text as you choose.
- **Get started** checklist for administrators (menu, and a card on My
  syllabi until it is done): name and logo, template, policy text, schedule,
  instructor sign-in and the LMS connection, each ticked off automatically
  with a link to where it is done.
- Branded error pages: "page not found" with a search box, "not allowed",
  and a "something went wrong" page that works even when the database is down.
- `SYLLABRARY_INSTITUTION_NAME` (or `setup_site --institution`) names the
  institution at first start-up, so "Your Institution" never shows.
- Access for people other than a syllabus's owner (see `docs/access.md`):
  every instructor of record on a covered section can edit and publish, so
  team-taught sections share one syllabus; owners can share one syllabus with
  a TA or co-author ("Edit drafts" or "Edit and publish", optional end date)
  from its new **Sharing** page; administrators can give access to one
  syllabus, a department or a college (**Admin, Access grants**), and
  "Edit and publish" department or college grants can approve syllabi that
  wait for review. Department editors start and edit syllabi from the
  compliance dashboard; a syllabus they start belongs to the instructor of
  record. **Reassign syllabi** moves syllabi between people, and **Match
  owners** gives syllabi to their instructor of record. Schedule syncs move
  ownership when the instructor changes. Every grant, change, removal and
  move is in the audit trail (`access.*`, `syllabus.owner_changed`).
- Site setting **Faculty can share their syllabi** (on by default).
- `sync_sis --allow-drop` and a matching box on **Import schedule**; the
  `SIS_SYNC_TERMS` setting chooses which terms a sync updates.
- `republish_shared_text` command, for shared text changes too big to
  republish while an administrator waits.
- `syllabrary.sh restore FILE --with-files` (and the same for the Linux
  service script) also puts back the `data` folder and saves the backup's
  settings as `.env.from-backup` to compare with `.env`. Backups record the
  Syllabrary version and database version, and a restore warns when they
  differ from the server's.
- `update --to vX.Y.Z` for `syllabrary.sh` and the Linux service script.
- Going back to an earlier version is described in the Linux (Docker and
  service) and Windows guides.
- Logging settings: `LOG_LEVEL`, `LOG_FORMAT=json`, `LOG_FILE`.
- `RUN_MIGRATIONS=false` for deployments that run several copies.
- `DJANGO_HSTS_INCLUDE_SUBDOMAINS` and `DJANGO_HSTS_PRELOAD`.
- The brand color must have at least 4.5:1 contrast with the white header text.
- Documentation: security and privacy guide, architecture overview,
  accessibility conformance report (draft), this changelog, SECURITY.md.
- CI: lint and format checks (ruff), coverage (at least 85%), dependency
  vulnerability scan (pip-audit), Django deployment checks, browser
  accessibility and security-policy checks, and a hardened container start.
  Dependabot for Python packages, the Docker base image and CI actions.
- Documentation website built from `docs/` (MkDocs), checked for broken
  links on every pull request and published to GitHub Pages from `main`.
- New guides: **For decision makers** (`docs/adopting.md`: what it stores,
  hosting, staff time, support, a pilot plan and the offices to involve) and
  a plain-language **glossary**.
- `.env.example` lists every setting, and a test checks that each setting the
  code reads is in it and in the settings reference.
- Community files: code of conduct, SUPPORT.md, GOVERNANCE.md, CITATION.cff,
  issue forms (bug, feature, install help, "We're evaluating / using
  Syllabrary") and a pull request checklist.

- **Works without Banner or D2L.** Site settings name the section ID
  students see (default "CRN"; for example "Class Nbr" or "Section ID") with
  an optional explanation, and the campus LMS, so faculty see only that LMS's
  steps for adding a syllabus link (D2L Brightspace, Canvas, Moodle,
  Blackboard Learn Ultra, or all).
- **Import schedule** page: downloadable `terms.csv` and `sections.csv`
  templates with example rows, and a table of every column with its longest
  length and an example. One column list in code drives the page, the
  templates, the CSV adapter and the docs.
- **Cross-listed courses:** an optional `crosslist_group` column. One syllabus
  can cover sections of different courses in the same group; the public page
  and search show every course code.
- **Topics courses:** sections keep their own titles (shown on the syllabus
  when different from the course's), and an optional `course_title` column
  sets the catalog title.
- `load_starter_template`: a neutral starter syllabus template, now loaded on
  first start. `SYLLABRARY_STARTER_TEMPLATE` takes `generic` (default), `usg`
  (the University System of Georgia example) or `false`.
- `/lti/canvas.json`: a Canvas LTI 1.3 configuration to paste or load by URL.
  LMS course mapping can take the term from a separate launch value (code or
  name, such as Canvas's term name) or a fixed term. New guide for D2L
  Brightspace, Canvas, Moodle, Blackboard Learn Ultra and Sakai
  (docs/lms-lti.md).
- `import_syllabi`: `--course-pattern` and `--crn-label`; 3- or 4-digit
  catalog numbers with a letter suffix are recognized, and `--crn-pattern`
  also applies to section IDs found in the text.
- An example SIS adapter package in `examples/sis_adapter_example/`, and a
  full adapter guide in docs/sis-adapters.md, with where each column usually
  comes from in PeopleSoft, Workday, Colleague, Jenzabar and Anthology.

### Security
- Content Security Policy and Permissions-Policy on every page. Scripts run
  only from Syllabrary's own files. `CSP_POLICY` and `CSP_REPORT_ONLY`
  settings for campuses with their own policy.
- Audit trail of who did what: sign-ins (password, campus, LMS), lock-outs,
  every syllabus action and version, CVs, imports, exports, LMS launches and
  course links, changes to logins, roles, departments, templates and
  settings (in the admin pages or by commands), and every command that
  changes data. Written to the `syllabrary.audit` log and stored in the
  database (Admin, Audit events): read-only, exportable to CSV, and chained
  with SHA-256 hashes so `verify_audit_log` detects tampering.
  `AUDIT_RETENTION_DAYS` and a nightly `prune_audit_log` job on every install
  path.
- Sessions end after 24 hours without activity (`DJANGO_SESSION_HOURS`), not
  two weeks. Secure cookies whenever HTTPS redirect is on.
- `requirements-lock.txt` pins every package with checksums; the Docker
  image installs from it.
- Encrypted backups with `syllabrary.sh` (`BACKUP_PASSPHRASE_FILE`), and
  for the Linux service install, a nightly backup timer with the same
  encryption.
- Linux service install: systemd sandboxing (read-only system, private
  devices, no extra privileges), packages installed from the lockfile with
  checksums, nginx version hidden.
- Windows/IIS install: app pool runs as its own identity, `X-Powered-By` and
  `Server` headers removed, packages installed from the lockfile, nightly
  audit clean-up task. Security settings sections in the Linux, Windows,
  Azure, AWS and Google Cloud guides.
- Docker Compose keeps each container's log to 10 files of 10 MB.
- Docker image: OS updates at build, health check; Compose drops all Linux
  capabilities for the app.
- Start-up warning when the example database password is in use.
- The LMS key set and Banner addresses must be web (http/https) addresses.
- **LMS accounts are no longer linked by email by default.** The first time
  an instructor opens Syllabrary from the LMS, they sign in to Syllabrary once
  (campus sign-in or a password) to connect their LMS account. A new
  per-LMS setting, **Trust the LMS email address for linking**, brings back
  matching by email, now for the Instructor role only (not teaching
  assistants or content developers) and never for administrator or
  turned-off accounts. Accounts already linked stay linked.
- The **Edit your syllabus** link from the LMS opens a "Continue as (name)"
  page; only its button signs in. Course-linking and Deep Linking forms in
  the LMS work once, for 15 minutes.
- LMS key sets must be `https://` (except with `DJANGO_DEBUG=true`) and at
  most 1 MB. Replaced LTI tool keys can be retired (admin action, or
  `manage.py retire_lti_keys`), so they stop being published.
- Student launches from the LMS, and refused launches, no longer store an IP
  address in the audit trail. New events: `lti.account_linked`,
  `lti.link_refused`, `lti.editor_opened`, `auth.sso_link_updated`.
- Campus sign-in: a first sign-in never connects to an administrator (staff)
  account by email unless `SSO_LINK_STAFF_BY_EMAIL=true`; the person sees
  how to have it connected by hand. OpenID Connect sign-ins with
  `email_verified=false` are refused (`SSO_OIDC_REQUIRE_EMAIL_VERIFIED=true`
  also refuses a missing claim). Email is no longer a default SAML ID;
  existing email-based links move to the NameID at the next sign-in.
- **Campus sign-in now refuses to start when `SSO_ALLOWED_EMAIL_DOMAINS` is
  empty.** Set it, or `SSO_ALLOW_ANY_DOMAIN=true`.
- Sign-in throttling counts failures in the database, so the limit holds
  across all workers and restarts. New per-address limit
  (`LOGIN_MAX_FAILURES_PER_IP`, default 50). Pauses start at 1 minute and
  double up to `LOGIN_LOCKOUT_MINUTES`; `manage.py unlock_login` ends one.
- `TRUSTED_PROXY_COUNT` (default 1): how many proxies to skip in
  `X-Forwarded-For` when finding a visitor's address.
- Uploaded CV PDFs are served with `Content-Security-Policy: sandbox`; the
  tagged-PDF check is capped at 20 MB of inflated data and 500 streams.
- The bundled Caddy refuses request bodies over 25 MB.
- **`docker-compose.yml` no longer defaults `POSTGRES_PASSWORD`** to
  `syllabrary`; Compose stops with a message if `.env` doesn't set it.
- New start-up warning (`syllabrary.W002`) when debug is off and neither
  `DJANGO_BEHIND_HTTPS_PROXY` nor `DJANGO_SSL_REDIRECT` is on.
- New installs encrypt backups by default: `configure` makes a passphrase
  file and sets `BACKUP_PASSPHRASE_FILE`. Unencrypted backups print a warning.
- `SECURITY.md`: private reporting through GitHub Security Advisories,
  acknowledgement within 5 business days, fixes aimed within 90 days. CI
  builds a CycloneDX SBOM (`sbom` artifact) to attach to releases.
- `docs/security.md`: data flow, student privacy (FERPA), multi-factor
  authentication guidance and a HECVAT answers appendix.
- Published syllabi can't be deleted, in the admin or by
  `import_syllabi --replace`: their versions are the public archive.
  Unpublish instead. Drafts that were never published can still be deleted.

### Changed
- Faster publishing: Next skips sections the institution provides, "Save
  and go to review" appears once everything required is filled in, Review
  has a Publish bar at the top, and after publishing My syllabi shows the
  links to add to the LMS course. Locked sections show "Added by your
  institution" and no longer count in "N of M filled in".
- New syllabi start with the instructors' names in "Instructor information"
  (emails stay private until the instructor adds one).
- The library opens on the current or next term, with "All terms" in the
  term list. With nothing published yet it says so, instead of "No syllabi
  match".
- Printed syllabi show the institution at the top and the page's address and
  print date at the bottom; instructor names no longer print white on white.
  A Print button sits next to the course title.
- Phones: the header menu and the editor's step list fold into buttons,
  editor buttons stack full width, and wide tables scroll inside their box.
- The header says "Sign in"; Change password and Sign out are in a menu
  under your name.
- The admin header shows your site's title, color and the Syllabrary mark,
  and the admin home page is grouped into Setup, Content, People,
  Integrations and Logs. "Social accounts" is hidden unless campus single
  sign-on is on.
- The "syllabus not posted yet" page names the instructor and suggests
  asking them. Version and update date are shown with a link to the version
  history.
- The formatting toolbar shows table row buttons only inside a table, and
  wraps less.
- Terms are ordered by start date (then code) everywhere, so term codes such
  as `2027-SP` and `2027-FA` list in the right order. Fill in terms'
  start dates.
- The CSV import keeps instructors with no `instructor_ids` value, using
  their email (or name) as the ID and logging a warning, instead of dropping
  them. Term codes and section IDs may only use letters, digits, `-`, `_`
  and `.`; rows that break this, or that have dates not written YYYY-MM-DD,
  are reported with their row number.
- A sync no longer overwrites a course's title with each section's title, so
  topics courses keep their catalog title.
- Choosing `SIS_ADAPTER=ethos` now stops with a message that it is planned,
  not usable yet.
- **Start a syllabus** lets faculty pick which earlier syllabus to copy, from
  any of their courses and terms, instead of always the most recent one for
  the same course. A copy from another course takes the new course's
  description and learning outcomes. Faculty with no syllabi yet see only the
  template.
- The whole codebase is formatted with ruff (no behavior change).
- The README is now an overview for colleges deciding whether to adopt
  Syllabrary. The administration reference moved to
  `docs/admin-reference.md` and now lists every setting in one place (the
  old `docs/installation-guide.md` points to it). Appendix B of the Linux
  guide is now "Common settings".
- Dependabot no longer proposes moving off Django 5.2 LTS or Python 3.12;
  their patch releases still come through.
- Guide screenshots are smaller (1600 pixels wide).
- A schedule sync changes only the terms in the data: a CSV export holding
  one term no longer marks every other term's sections "no longer listed".
  Without `--term`, Banner syncs only terms that have not ended. A sync that
  would mark more than a fifth of a term's sections (or all of them) as no
  longer listed keeps them and warns instead.
- Schedule file mistakes (missing columns, bad dates, a CRN twice in one term,
  values too long) give a message naming the file, row and column instead of
  a server error or a traceback, and nothing is saved. Semicolon-separated
  files work. Dates typed in **Admin, Terms** are kept when the SIS gives none.
- Changing shared text, a template, or a department's subjects or college
  republishes only the published syllabi it affects, and only in terms that
  have not ended: archived terms keep the wording they were published with.
  More than 200 at once are left for `republish_shared_text`, and the admin
  page says so.
- `load_starter_template` and `load_usg_template` run again only add missing sections and keep your
  edits; `--reset` puts back the original wording.
- The admin syllabus page uses search boxes for sections and owner instead of
  listing every section.
- The public library and the start list need fewer database queries. Start a
  syllabus lists only sections still in the schedule, in terms that have not
  ended.
- `update` installs the newest released version (version tag) instead of the
  newest code, or the main branch when nothing is released yet.
- The compliance dashboard uses the campus time zone (`TIME_ZONE`) for
  "today".
- The "Print or save as PDF" button and the LMS Deep Linking return page
  use script files instead of inline scripts.

### Fixed
- A Banner sync no longer fails, losing everything, on the first dropped
  connection (seen on a real 27-minute sync).
- Guides: the set-up page now covers `sync_departments`, the USG template
  setting and what `prefill_drafts` does; departments are marked optional;
  the Docker try-it appendix says how to use another port; `.gitignore`
  covers the `venv`, `logs` and `web.config` the Windows installer makes.
- Windows updates: `install.ps1` stops the site while it replaces Python
  packages. Before, an update while the site ran could leave a package
  half-replaced, because Windows won't overwrite files in use.
- Windows: `install.ps1` locks down `.env` by the fixed IDs of
  Administrators and SYSTEM, so it also works on Windows in other languages;
  it checks for Python 3.10 or newer.
- Docker and the Linux service start gunicorn with `--no-control-socket`.
  gunicorn 26 and later open an admin socket in the home folder, which logged
  an error on read-only file systems and under a random user ID (OpenShift).
- SQL Server installs no longer swap a locked package: the SQL Server
  driver's msal needs `cryptography<51`, so installing it replaced the
  locked cryptography (and an update swapped it back and forth, with a pip
  "dependency conflicts" error). cryptography is now held at 50.0.2 in the
  lock for every install, until msal allows 51.
- The Windows guide asks for Python 3.14 (3.12 no longer has Windows
  installers) and gives a two-line command to install HttpPlatformHandler.
- Institution-wide shared text in the editor is credited to the institution's
  name (for example "Provided by Example University") instead of "Your
  institution".
- Docs name the admin pages as they appear: Shared syllabus text and LMS
  connections.
- Guide screenshots rebuilt with the neutral starter template and the
  Syllabrary logo; new Get started picture in the feature guide.
- Linux service install: restoring a backup left the tables owned by the
  `postgres` administrator, so Syllabrary got "permission denied". Restores
  now run as Syllabrary's own database login. If you restored with the old
  script, update and restore the same backup again.
- Syllabrary runs on Python 3.10 again, so the Linux service install works on
  Ubuntu 22.04 and Debian 12 as its guide says. CI now also runs the tests on
  Python 3.10.

[Unreleased]: https://github.com/mrothlis/Syllabrary/compare/v0.9.1-alpha...HEAD
[0.9.1-alpha]: https://github.com/mrothlis/Syllabrary/compare/v0.9.0-alpha...v0.9.1-alpha
[0.9.0-alpha]: https://github.com/mrothlis/Syllabrary/releases/tag/v0.9.0-alpha
