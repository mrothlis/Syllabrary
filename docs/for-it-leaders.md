# For IT leaders: what running Syllabrary asks of your team

For a CIO, IT director or information security officer deciding whether
their team can take Syllabrary on. It says plainly who does what in each
environment, how many hours it takes, how it is kept secure and up to date,
what happens if the project's maintainer disappears, and what is not proven
yet. The step-by-step detail is in [Running Syllabrary](operations.md),
[Security, privacy and operations](security.md) and the
[install guides](INSTALL.md).

## Contents

1. [In one minute](#in-one-minute)
2. [No spare server, specialists or processes?](#no-spare-server-specialists-or-processes)
3. [What you would be running](#what-you-would-be-running)
4. [Who does what, in each environment](#who-does-what-in-each-environment)
5. [How much time it takes](#how-much-time-it-takes)
6. [Security posture](#security-posture)
7. [Maintenance calendar](#maintenance-calendar)
8. [How updates work, and how to go back](#how-updates-work-and-how-to-go-back)
9. [If the maintainer becomes unavailable](#if-the-maintainer-becomes-unavailable)
10. [What is still alpha or untested](#what-is-still-alpha-or-untested)
11. [Decisions to make before you start](#decisions-to-make-before-you-start)


## In one minute

- **Small and ordinary.** A standard Django web application and a
  PostgreSQL database, in a container. Three moving parts, no student
  records, read-only access to the course schedule.
- **Designed to need little routine work.** Backups, health checks, the
  schedule sync, security patches **and new versions** install on their
  own: every Sunday the server backs up, updates, runs a smoke test, **rolls
  itself back** if the check fails, and emails what it did. It never takes a
  new major version or one with steps to do by hand; those wait for a
  person, with an email saying so.
- **Set up with one command** (`sudo ./syllabrary.sh setup`, about 15
  minutes), or with **no server at all** through the Deploy to Azure button.
- **Estimated effort** (not yet measured at a college in production; see
  [How much time it takes](#how-much-time-it-takes)): about **8 to 24
  hours** of IT time to set up (mostly other teams' tickets: DNS, a
  database view, single sign-on), about **1 hour a month**, and **under an
  hour a term** with automatic updates on.
- **The content belongs to a functional owner**, usually the registrar or
  academic affairs, not to IT: the template, policy text, departments,
  chairs and term set-up are done in the web pages.
- **The real risks are honest ones**: it is **alpha** software with a
  **single volunteer maintainer** and no paid support. It is MIT-licensed and
  built on mainstream technology, so a college can always keep running and
  fixing its own copy, but your team should be comfortable with that before
  production.

## No spare server, specialists or processes?

The three things a CIO usually lacks for one more application, and how
Syllabrary is built around each.

**No hardware to spare.** It needs one small machine (2 CPUs, 4 GB of
memory, 40 GB of disk), and it doesn't have to be yours:

- **Deploy to Azure** ([the one-click way](install/azure.md#the-one-click-way)):
  a form in the Azure portal creates the app, a managed database with daily
  backups, the scheduled jobs and the weekly patches. There is no server to
  buy, patch or back up; Azure bills it monthly. Not yet run on a real
  subscription (see [what is untested](#what-is-still-alpha-or-untested)).
- **A small VM in any cloud or on premises**, with the guided setup.
- AWS and Google Cloud have step-by-step guides for their own container
  services ([INSTALL.md](INSTALL.md)).

**No specialists.** Running it takes someone who can follow written steps
and paste commands, not a Linux, Python or database expert:

- **One guided command** installs everything and asks only what it must:
  the web address, HTTPS, the time zone, the first administrator, the mail
  relay. It ends by checking every part and saying how to fix anything that
  isn't right.
- **Routine work runs itself**: backups (encrypted, copied offsite when you
  name a place), a monthly restore test that proves the backups actually
  restore, the hourly health check, the nightly schedule sync, and weekly
  updates with automatic rollback. People hear about it only by email, and
  only when something needs them.
- **Health at a glance**: the admin home page says "Site health: all good"
  or how many things need a look, and **Site check** says what each one is
  and how to fix it, including the last update.
- **`sudo ./syllabrary.sh check`** diagnoses a broken server in plain
  words, each problem with its fix.
- The day-to-day owner is the registrar or academic affairs, in web pages,
  not IT ([Who does what](#who-does-what-in-each-environment)).

**No processes to write.** The [IT kit](it-kit/README.md) has ready-made
paperwork to adopt as it is: a change request for term updates, the
security questionnaire answers (HECVAT Lite areas) as a spreadsheet with
blanks for your parts, a yearly restore test, an alert card for on-call
saying what each email means and what to do, and a first-week checklist.
The [maintenance calendar](#maintenance-calendar) is the whole schedule.

## What you would be running

| Part | What it is | Notes |
|---|---|---|
| The app | Django 5.2 (long-term support), Python 3.12, gunicorn | About 20,000 lines of Python. Published as a signed container image for each release. |
| The database | PostgreSQL 17 (SQL Server and MySQL also tested) | All data lives here: syllabi, versions, settings, CVs. |
| HTTPS | Caddy in the Docker setup, or your own load balancer or IIS | Automatic certificates, or your own. |
| Scheduled jobs | cron, systemd timers, Windows tasks, or the cloud platform's scheduler | Nightly backup and schedule sync, hourly health check, weekly patches. |

**Connections to your systems**, all optional except the schedule:

| System | What Syllabrary needs | Direction |
|---|---|---|
| Student information system | Two read-only database views of terms and sections (or approval to read Banner's public class search) | Syllabrary reads, nightly |
| Instructor directory | A read-only view of instructor ID, email and sign-in ID | Syllabrary reads, nightly |
| Single sign-on | A SAML or OpenID Connect application registration | Sign-in |
| LMS | Nothing (plain links), or an LTI 1.3 registration | Students and faculty follow links |
| Mail relay | Permission to send from one address | Health alerts to administrators |

Install paths, from most to least tested: Linux with Docker (recommended),
Linux without Docker, Windows Server with IIS, and Azure, AWS or Google
Cloud ([INSTALL.md](INSTALL.md)).

## Who does what, in each environment

**R** does the work, **A** is accountable (decides and signs off), **C** is
consulted, **I** is kept informed. "Functional owner" is the office that
owns syllabus policy, usually the registrar, the provost's office or
academic affairs. "Maintainers" are the open-source project's maintainers,
who are volunteers, not a vendor.

| Activity | Environment | IT staff | Functional owner | Maintainers | Information security |
|---|---|---|---|---|---|
| Write, test and release the code; fix bugs | Development (the project's) | I | C (reports problems) | **R, A** | I |
| Security fixes and the weekly patched image | Development (the project's) | I | | **R, A** | I |
| Change Syllabrary's code for your institution | Development | Not needed; ask the project instead | C | R (review) | |
| Provide and patch the test server | Test | **R, A** | | | C |
| Refresh test from production | Test | **R** | **A** (when) | | C (if anonymized) |
| Install a new release on test | Test | **R, A** | I | C | |
| Check a new release works for faculty | Test | C | **R, A** | | |
| Provide and patch the production server | Production | **R, A** | | | C |
| Install a new release on production | Production | **R** | **A** (approves the date) | C | I |
| Backups and restore tests | Production | **R, A** | I | | C |
| Single sign-on, mail relay, schedule views, LMS registration (one-time) | Production | **R, A** | C | C (documentation) | C |
| Respond to health-alert emails | Production | **R** | I | C (if it's a bug) | |
| Template, policy text, departments, chairs, site settings | Production | | **R, A** | | |
| Who is an administrator | Production | C | **A** | | C |
| Start a new term (checklist) | Production | C (term codes) | **R, A** | | |
| Faculty help and training | Production | | **R, A** | C (feature guide) | |
| Security review before go-live | All | C | C | C (security.md, HECVAT answers) | **R, A** |
| Respond to a security incident on your server | Production | **R** | I | C | **A** |
| Report a vulnerability in Syllabrary | All | R (report privately) | | **R, A** (fix and advisory) | I |

## How much time it takes

These are **estimates** from the install guides and test installs. No
college has yet run Syllabrary through a full term in production, so treat
them as a starting point and plan some slack for the first term.

**Setting up (one time)**

| Task | Hours | Notes |
|---|---|---|
| A server: Ubuntu VM with 2 CPUs, 4 GB memory, 40 GB disk | 1 to 2 | Through your usual VM request. None with Deploy to Azure. |
| Install with `syllabrary.sh setup`, including HTTPS, email alerts, backups and automatic updates | 0.5 to 2 | Mostly waiting for DNS and a certificate, if those take a ticket. Deploy to Azure: about 15 minutes in the portal. |
| Schedule connection: two read-only views and an account | 2 to 6 | A database administrator's time. Banner's public class search instead: under 1 hour plus approval. |
| Single sign-on registration and testing | 2 to 4 | Optional for a pilot. |
| Mail relay for alerts | 0.5 to 1 | The setup command asks for it and sends a test email. |
| Backups copied off the server | 0.5 to 2 | Name a mounted share or cloud remote once (`BACKUP_OFFSITE_DEST`) and every backup copies itself; the health alerts say when a copy fails. |
| A test copy | 1 to 3 | Strongly recommended. |
| LMS | 0 to 4 | 0 for plain links (the pilot default); 2 to 4 for LTI 1.3. |
| **Total** | **8 to 24** | **3 to 6** for a minimal pilot: one server (or Deploy to Azure), local logins with two-factor codes, plain LMS links. |

**Running it**

| Period | Hours of IT time | What |
|---|---|---|
| Each month | Under 1 | Glance at the Site check page (it watches the offsite copies and the automatic monthly restore test for you); reboot for OS updates in your normal window. Patches install themselves. |
| Each term | 0.5 to 2 | With automatic updates on: refresh test and glance at Site check. Without, or for a release left for a person: install it on test, then on production. |
| Each year | 1 to 2 | Review administrators; check supported versions. (Restore tests run monthly by themselves.) |
| Unplanned | Varies | Acting on an alert (a failed sync usually means a view or password changed; the [alert card](it-kit/alert-card.md) says what each email means). Security fixes install themselves the next Sunday with automatic updates on, or in about 30 minutes by hand. |

The functional owner spends more time than IT: setting up the template and
policy text at the start (a few days of work spread over weeks), and 1 to 3
hours each term on the **Start a new term** checklist.

## Security posture

**Data it holds**: terms, courses, sections, course descriptions and
learning outcomes from the schedule; instructor names, emails and SIS IDs;
syllabus text and every published version; optional faculty CVs; user
accounts (password hashes, or none with single sign-on); an audit trail of
sign-ins and changes; an LTI signing key. Details:
[What Syllabrary stores](security.md#what-syllabrary-stores).

**Data it does not hold**: no student records of any kind. Students read
public pages without signing in, and an LMS launch by a student stores
nothing about them. No grades, enrollments, financial or health
information. It sends nothing to the project or any third party.

| Area | How it is handled |
|---|---|
| Sign-in | Your single sign-on (SAML or OpenID Connect), with your identity provider's multi-factor authentication. Username-and-password sign-ins get **built-in two-factor codes** from an authenticator app, required for administrators by default (and optionally everyone), with recovery codes. Local passwords can be limited to a break-glass administrator. Repeated failed sign-ins are slowed down. |
| Access | Faculty edit only their own sections' syllabi; departmental editors and chairs only their areas; administrators are few and can be granted by an identity-provider group, so access ends when someone leaves it. |
| Audit | Every sign-in, publish and administrative change is recorded with who, when and from where, in a tamper-evident chain (each event carries a hash of the one before); a daily check alerts administrators if anyone altered it. Also written to the server log for your log system. |
| Browser protections | A strict Content Security Policy (no inline scripts), HSTS, secure cookies, and frame protection on every page; checked automatically on every change. |
| Patching | The server: the OS's automatic security updates. The app image: rebuilt weekly by the project with the newest OS fixes, scanned, signed, and installed by itself with backup and rollback. The app and its libraries: releases, installed by themselves on Sundays with automatic updates on (never a new major version or one with steps by hand). See [Automatic updates](operations.md#automatic-updates). |
| Supply chain | Every Python package pinned with checksums; Dependabot updates; vulnerability scans of the packages and the image on every change and every release; release images signed (Sigstore) with build provenance and SBOMs. See [releases.md](releases.md). |
| Least privilege | The app runs as an ordinary user with no Linux capabilities and a read-only filesystem; the database isn't reachable from outside the server; schedule access is `SELECT` on two views. |
| Backups | Nightly, encrypted (AES-256) by default on new installs, with the passphrase kept off the server; copied offsite as they are made when `BACKUP_OFFSITE_DEST` names a place; a restore is one command, and the newest backup is restore-tested monthly into a scratch database. Recovery point: about a day. |
| Incident response | Vulnerabilities in the software: reported privately, acknowledged within 5 business days, critical and high fixes aimed within 7 days ([SECURITY.md](../SECURITY.md)). Incidents on your server: your own process, with the audit trail and a one-command shutdown. |
| Questionnaires | HECVAT-style answers, and which are yours as the operator: [security.md, appendix](security.md#appendix-security-questionnaire-answers), also as a [spreadsheet](it-kit/hecvat-lite-answers.csv). Accessibility: a draft conformance report ([accessibility.md](accessibility.md)). |

## Maintenance calendar

| When | What | Who |
|---|---|---|
| Hourly, nightly, weekly | Health check, backups (with their offsite copies), schedule sync, security patches and new versions: automatic, email on trouble and after each update | The server |
| Monthly | Restore the newest backup into a scratch database and check it (`verify-backup`): automatic, email on failure | The server |
| Monthly (under 1 hour) | Admin home page says "Site health: all good"? Reboot if the OS asks | IT staff |
| Each term, between terms (0.5 to 2 hours) | Refresh test; install any release the Sunday job left for a person, on test, then production | IT staff, functional owner checks test |
| Each term, before classes | Start a new term checklist | Functional owner |
| Yearly (1 to 2 hours) | Administrator review, certificate if not automatic | IT staff, functional owner |
| On an advisory (none to 30 minutes) | The fix installs itself the next Sunday with automatic updates on; install it sooner by hand if the advisory says to | IT staff |

The full calendar is in [Running Syllabrary](operations.md#maintenance-calendar).

## How updates work, and how to go back

- **You choose how much updates itself.** On Linux with Docker,
  `AUTO_UPDATES` is `all` (security patches, fix releases, and feature
  releases a week after they come out), `fixes`, `security` (patches of the
  version you run only) or `off`. A new major version, or a release whose
  notes have steps to do by hand, is never installed by itself, and never
  skipped past; administrators get an email instead. Every automatic update
  is the same safe `update` below, and is emailed and shown on Site check.
- **One command, with a safety net.** On Linux, `update` backs up (and
  refuses to go on if the backup fails), switches to the new release, starts
  it, runs a smoke test of the main pages, database and security headers,
  and if anything fails, **puts back the old version and the pre-update
  database by itself**. A problem found later is undone with `rollback`.
  This was tested end to end with a deliberately broken release.
- **Test, then production.** The same signed image runs on both; only
  settings differ. A test copy shows a TEST banner on every page and can be
  refreshed from production with personal details removed.
- **Windows and cloud** installs back up through the database team or the
  platform and go back by switching to the previous revision or version;
  the Windows installer runs the same smoke test but does not roll back by
  itself. See [Updating, and going back](operations.md#updating-and-going-back).

## If the maintainer becomes unavailable

**The risk, plainly:** Syllabrary has one maintainer, who works on it as a
volunteer. There is no company behind it, no paid support and no
service-level agreement. If the maintainer stops, new features and fixes
stop too, and security fixes to Syllabrary's own code would fall to
whoever runs it.

**What limits that risk:**

- **MIT license.** Your institution may keep using, changing and
  redistributing its copy forever, with no fees and no permission needed.
- **Mainstream technology.** Django and PostgreSQL are among the most
  common web technologies; any developer or contractor who knows Python can
  read and fix it. There is nothing proprietary or unusual to learn.
- **Fork-ready.** The whole build, test, scan, sign and publish process is
  in the repository's GitHub Actions. A fork gets its own signed release
  images by pushing a version tag, with no changes (point
  `SYLLABRARY_IMAGE` at the fork's image). Dependabot keeps proposing
  library updates in a fork too.
- **The libraries keep getting fixed.** Most security fixes are in Django
  and the libraries, whose own projects keep releasing them; applying them
  is a dependency update, which CI tests automatically.
- **Your data is yours, in a standard format.** Everything is in an
  ordinary PostgreSQL database; published syllabi are plain web pages that
  any web archiving tool can capture. Leaving means keeping a database
  backup and an archive of the public pages.
- **Shared ownership is invited.** The project wants co-maintainers from
  colleges that use it ([GOVERNANCE.md](../GOVERNANCE.md)). An institution
  that adopts it is encouraged to name someone who can review changes and
  cut a release.

**What your team should plan for:** a person (in IT or a partner office)
who can follow the install guides and read logs, and, if the project went
quiet, could apply dependency updates in a fork, or a decision now on when
you would move to something else.

## What is still alpha or untested

Syllabrary is version **0.9 alpha**. What is tested and what isn't:

**Tested**

- The full test suite (about 570 tests, at least 85% code coverage) on
  PostgreSQL, plus Python 3.10 on SQLite, on every change; SQL Server and
  MySQL were tested in full during development.
- The Linux Docker install end to end, the Linux install without Docker
  end to end, and the Windows IIS install end to end on Windows Server 2022
  and 2025 (in CI).
- The container image the way Google Cloud Run, Azure Container Apps and
  AWS ECS run it (read-only, random user, behind an HTTPS proxy).
- Automated accessibility checks (axe, WCAG 2.1 AA) of the main pages on
  every change.
- Single sign-on over SAML and OpenID Connect, against a local test identity
  provider.
- LTI 1.3 against the public saLTIre test platform.
- The Docker update with automatic rollback, the manual rollback and the
  weekly patch path, end to end with test releases.

**Not yet tested, or not yet done**

- **No college has run it through a full term in production.** The effort
  estimates above are estimates.
- The release pipeline has published one release (0.9.1-alpha: built,
  smoke-tested, scanned, signed, with SBOMs). The image is `linux/amd64`
  only, with the PostgreSQL driver only.
- **Deploy to Azure** has not been deployed on a real subscription (the
  template is checked for consistency in CI).
- Automatic version updates (`update --auto`) are tested for which release
  they choose; the install, smoke test and rollback they run are the same
  `update` tested end to end.
- The Linux-without-Docker update's automatic rollback runs end to end in
  CI on a real systemd server (install, a deliberately broken update rolled
  back with data kept, a good update, and a manual rollback).
- Azure, AWS and Google Cloud installs have not been run on the real
  platforms (the image is tested the way they run it).
- On Windows: IIS HTTPS binding, URL Rewrite and the scheduled tasks.
- A real institutional identity provider (single sign-on was tested with a test
  provider) and a production LMS (LTI was tested with a test platform).
  Plain links to syllabi from the LMS need no registration.
- The example Banner database views in the docs have not been run against a
  real Banner database.
- **No independent penetration test** has been done.
- **Manual accessibility testing** (screen readers, keyboard-only
  completion of every task) is not done; the conformance report is a draft.
- Built-in two-factor sign-in is new in this version; it covers
  username-and-password sign-ins only (single sign-on uses your identity
  provider's MFA).
- One maintainer (see above).

## Decisions to make before you start

1. **Who is the functional owner** (registrar, provost's office, academic
   affairs), and who are the first administrators?
2. **Where it runs**: no server to spare? Deploy to Azure. Otherwise a
   Linux VM with Docker is the lightest to run; use the platform your team
   already patches and backs up.
3. **Pilot scope**: a minimal pilot (local logins, plain LMS links, one
   department) can start in a day of IT time; single sign-on, the
   directory and LTI can follow.
4. **A test copy**: recommended from the start.
5. **Automatic updates**: `all` is recommended (`setup` or
   `schedule-jobs` asks); `fixes` on production if your change process
   wants a person to approve each feature release.
6. **Your institution's reviews**: security review and data classification
   (information security), software or contract review if your institution
   requires one for open-source software, accessibility review.
7. **Continuity**: who would maintain your copy if the project went quiet,
   and whether your institution wants to help maintain the project.
