<h1 align="center">
  <img src="syllabrary/static/syllabrary/brand/logo.svg" alt="Syllabrary" width="360">
</h1>

<p align="center"><strong>Every syllabus, written once, public in one place, linked from every course.</strong><br>
Free, open-source syllabus authoring and public posting for colleges and universities.</p>

<p align="center">
  <a href="https://github.com/mrothlis/syllabrary/actions/workflows/ci.yml"><img src="https://github.com/mrothlis/syllabrary/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/mrothlis/Syllabrary"><img src="https://api.scorecard.dev/projects/github.com/mrothlis/Syllabrary/badge" alt="OpenSSF Scorecard"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://github.com/mrothlis/syllabrary/releases"><img src="https://img.shields.io/github/v/release/mrothlis/syllabrary?include_prereleases&amp;sort=semver" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/python-3.10%20to%203.15-blue.svg" alt="Python 3.10 to 3.15">
  <img src="https://img.shields.io/badge/Django-5.2%20LTS-0c4b33.svg" alt="Django 5.2 LTS">
  <a href="docs/accessibility.md"><img src="https://img.shields.io/badge/WCAG%202.1%20AA-draft%20report-1f3a5f.svg" alt="WCAG 2.1 AA (draft conformance report)"></a>
</p>

<p align="center">
  <a href="docs/install/linux-docker.md#appendix-a-try-it-on-your-own-windows-or-mac-computer"><strong>Try it in 20 minutes</strong></a> ·
  <a href="docs/feature-guide.md"><strong>Feature tour</strong></a> ·
  <a href="docs/INSTALL.md"><strong>Install</strong></a> ·
  <a href="docs/README.md"><strong>Docs</strong></a> ·
  <a href="docs/adopting.md"><strong>For decision makers</strong></a> ·
  <a href="docs/for-it-leaders.md"><strong>For IT leaders</strong></a>
</p>

![The public syllabus library: a "Find a course syllabus" page with a search box, term and subject filters, and a grid of syllabus cards for Spring 2027 courses at a fictional university.](docs/screenshots/guide/student-browse.jpg)

<p>
  <a href="docs/feature-guide.md#the-step-by-step-editor"><img src="docs/screenshots/guide/faculty-editor-text.jpg" width="32%" alt="The faculty editor: one syllabus section per step, with help text, a formatting toolbar, a prefilled course description and a list of steps showing progress."></a>
  <a href="docs/feature-guide.md#institution-wide-compliance"><img src="docs/screenshots/guide/admin-compliance.jpg" width="32%" alt="The compliance dashboard: the share of sections with a published syllabus this term, with totals for every department."></a>
  <a href="docs/feature-guide.md#inside-the-lms"><img src="docs/screenshots/guide/lms-student.jpg" width="32%" alt="A College Algebra syllabus opened inside an LMS course, as a student sees it."></a>
</p>

*Faculty editor · compliance dashboard · a syllabus inside the LMS. All
screenshots use a fictional institution.*

**Where to start:**

- **Just want to see it?** [Try it on your own Windows or Mac in about
  20 minutes](docs/install/linux-docker.md#appendix-a-try-it-on-your-own-windows-or-mac-computer),
  with sample data, nothing involving your IT department. Or skim the
  [feature tour](docs/feature-guide.md) with screenshots of every page.
- **Deciding whether to adopt it?** Read
  [For decision makers](docs/adopting.md): what it solves, what it asks of
  each office, and a suggested one-department pilot.
- **Asked to install or evaluate it for IT?** Read
  [For IT leaders](docs/for-it-leaders.md) (effort, security, risks), then
  [choose your setup](docs/INSTALL.md).

## Why Syllabrary

- **Public syllabi, on time.** Every published syllabus is in one searchable
  public library, and a dashboard shows which sections still need one, so a
  public-syllabus requirement becomes something you can measure.
- **Consistent policy text.** Approved institution, college and department
  statements appear on every syllabus automatically, locked where they must
  not change, and update everywhere when the wording changes.
- **Less retyping for faculty.** Course details come straight from your
  student information system every night, and an earlier syllabus carries
  forward to the new term.
- **One stable link per section.** Each section has a permanent web address
  that always opens its current syllabus, ready to paste into the LMS.
- **Your data stays with you.** You run it on your own server or cloud
  account. It stores no student records and never writes to your SIS or LMS.

## Who it's for

| You are… | Syllabrary gives you… |
|---|---|
| **Registrar or academic leadership** | A public syllabus library and a compliance dashboard by term and department, with CSV export. Start with [For decision makers](docs/adopting.md). |
| **Faculty** | A guided form, prefilled from the schedule, with policy text already in place, copy-forward of one syllabus or a whole term, and help on every page. See the [feature tour](docs/feature-guide.md#faculty). |
| **Department chairs** | Their department's progress, shared department wording, and optional review before publishing. Administrators keep the department of every subject and course up to date on one page. |
| **IT staff** | One small web app and database, set up with one guided command (or no server at all, with Deploy to Azure), signed release images, automatic weekly updates that check the site and roll back by themselves, two-factor sign-in for administrators, and ready-made paperwork in the [IT kit](docs/it-kit/README.md). See [For IT leaders](docs/for-it-leaders.md) (who does what, hours, security, risks) and [Install](docs/INSTALL.md). |
| **Students** | Every syllabus in one searchable place, readable on a phone, with past versions kept. |

## What it does

- **For faculty**: a step-by-step editor with help text, formatting, draft
  saving, a review page and a required-sections check; one syllabus for
  several identical sections; co-instructors and sharing with a TA; copy to
  a new term, one syllabus or a whole term at once; "How do I…" help on
  every page and a one-page printable quick start; an optional public CV.
- **For students and the public**: a library searchable by term, subject,
  title, section ID or instructor; one permanent link per section; every
  published version kept in a public archive; print or save as PDF from the
  browser.
- **For chairs and registrars**: a compliance dashboard with CSV export,
  department and college editors, and optional review before publishing.
- **For administrators**: the syllabus template and locked policy text,
  shared text by institution, college or department, branding, a nightly
  schedule sync, importing existing Word and PDF syllabi, and an audit trail.
- **For IT**: a Connections page that shows every connection (schedule,
  instructor directory, departments, sign-in, LMS, email, scheduled jobs)
  with its status and last run, where administrators can run it now or adjust
  its settings (secrets stay on the server), with a CSV upload as the
  fallback where a connection can't be live, plus a data
  map of every field from each institutional system into Syllabrary; a Site check
  page that shows green, yellow or red for HTTPS, email, backups, syncs and
  other settings; health alerts by email when a
  sync or backup fails or the certificate is about to expire; and a Start a
  new term checklist.

The interface is in English; translation support is planned. Everything, with
screenshots, is in the [feature tour](docs/feature-guide.md).

## Works with your systems

| Area | Works with | Tested |
|---|---|---|
| Course schedule ([SIS](docs/glossary.md#sis)) | Live, every night: read-only database views of any SIS that IT staff can query (Banner, Colleague, PeopleSoft, Jenzabar and others), or Banner 9 public class search. Fallback: CSV files from any SIS, read nightly from a folder or uploaded in the browser. Ellucian Ethos is planned. | Database views: automated tests with a stand-in database, not yet a live SIS database. CSV: automated tests and the end-to-end Linux installs. Banner: automated tests with made-up responses |
| [LMS](docs/glossary.md#lms) | [LTI 1.3](docs/glossary.md#lti-13) with [Deep Linking](docs/glossary.md#deep-linking): D2L Brightspace, Canvas, Moodle, Blackboard, Sakai. A plain link works in any LMS. | LTI only on the saLTIre LTI 1.3 test platform, not yet a production LMS |
| Sign-in | Local usernames and passwords; [SSO](docs/glossary.md#sso) with [SAML 2.0](docs/glossary.md#saml) or [OpenID Connect](docs/glossary.md#oidc-openid-connect) (Shibboleth, ADFS, Entra ID, Okta, Google), with an optional [instructor directory](docs/instructor-directory.md) from IT staff (a read-only database view or web address; a CSV file as a fallback) to match each person to their courses | Automated tests; not yet with a live institutional identity provider |
| Hosting | Linux with [Docker](docs/glossary.md#docker); Linux service without Docker; Windows Server with IIS; Azure; AWS; Google Cloud | Linux with Docker and Linux service: end to end on fresh Ubuntu 24.04 servers. Windows IIS, Azure, AWS and Google Cloud: not yet run on real servers or accounts |
| Database | PostgreSQL; Microsoft SQL Server; MySQL or MariaDB; SQLite for trials | PostgreSQL on every change; SQL Server 2022 and MySQL 8.4: full test suite run by hand |

## Compared with hosted syllabus tools

Several companies sell hosted syllabus management. Their features, prices
and terms **vary by vendor; check with each**. This table states facts about
Syllabrary only, including what it lacks, so you can put the same questions
to any vendor.

| Question | Syllabrary | Hosted tools |
|---|---|---|
| Hosting | Your institution's own server or cloud account | Varies by vendor; check with each |
| License cost | None (MIT License); you pay for hosting and staff time | Varies by vendor; check with each |
| Source code available | Yes, all of it | Varies by vendor; check with each |
| Where the data lives | Wherever you install it | Varies by vendor; check with each |
| LTI 1.3 | Yes, with Deep Linking | Varies by vendor; check with each |
| Single sign-on | Yes, SAML 2.0 and OpenID Connect | Varies by vendor; check with each |
| Locked policy text | Yes, by institution, college or department | Varies by vendor; check with each |
| Public syllabus library | Yes, searchable, with a version archive | Varies by vendor; check with each |
| Support | Community only: no vendor support and no SLA | Varies by vendor; check with each |
| PDF export | Not built in yet (a browser can print or save a syllabus as PDF) | Varies by vendor; check with each |
| SIS connection | Read-only database views of any SIS, Banner 9 class search, or CSV files as a fallback; no Ellucian Ethos yet | Varies by vendor; check with each |

## Project status

**Alpha (v0.9.1-alpha).** This is an early public release: expect rough
edges, and expect settings and database changes before 1.0. The faculty editor, public library, compliance
dashboard, nightly schedule sync (read-only SIS views, Banner 9 class search, or CSV files), LTI 1.3 and single
sign-on work, and the Linux install paths have been tested end to end on
fresh servers. Syllabrary has not yet run in production at an institution; LTI has
been tested only against a public test platform, and sign-on not yet with a
live institutional identity provider. A one-department pilot is the right first
step, and [For decision makers](docs/adopting.md#a-suggested-pilot) suggests
one.

## Try it

See it on your own Windows or Mac computer with fictional sample data, in
about 20 minutes, using Docker Desktop. Nothing involves your IT department:
[try it on Windows or Mac](docs/install/linux-docker.md#appendix-a-try-it-on-your-own-windows-or-mac-computer).

## Install it

**[Choose your setup](docs/INSTALL.md)**, then follow one guide from top to
bottom. Each is written for someone who has never run a server: what to ask
IT for, every command to copy and paste, what you should see after each one,
and how to fix what goes wrong. On a Linux server with Docker, in outline:

```sh
cd /opt
sudo git clone https://github.com/mrothlis/syllabrary.git
cd /opt/syllabrary
sudo ./syllabrary.sh setup   # Docker, settings, HTTPS, first admin, email, backups, automatic updates
```

`setup` asks a few questions, takes about 15 minutes, and ends by checking
every part. **No server to spare?** The
[Deploy to Azure button](docs/install/azure.md#the-one-click-way) sets it up
on Azure's managed services from a form in the portal.

The same helper makes and restores backups, keeps Syllabrary up to date by
itself every Sunday (backing up first, then checking the site and rolling
back by itself if the check fails, and emailing what it did), and removes
everything (`sudo ./syllabrary.sh help`). Ready-made paperwork for IT (a
change request, security questionnaire answers, an alert card) is in the
[IT kit](docs/it-kit/README.md). How to run test and
production copies, patch each layer and go back after an update is in
[Running Syllabrary](docs/operations.md).
Every setting is in the [settings reference](docs/admin-reference.md#4-settings-reference).

## Security, privacy and accessibility

- **Security and privacy**: what is stored, who can do what, the audit trail
  and backups are in [docs/security.md](docs/security.md). Report a
  vulnerability privately as described in [SECURITY.md](SECURITY.md), which
  also lists the supported versions and how fast fixes come.
- **Signed releases**: each release image is scanned, signed and published
  with its software bill of materials, and rebuilt weekly with operating
  system fixes ([docs/releases.md](docs/releases.md)).
- **No student records**: Syllabrary reads only the course schedule, and
  keeps nothing about students who open a syllabus from the LMS.
- **Accessibility**: built for WCAG 2.1 AA; see the
  [accessibility conformance report (draft)](docs/accessibility.md).

## Roadmap

1. Ellucian Ethos adapter (Banner, Colleague)
2. LTI 1.3: test with production LMSs
3. Single sign-on: test with live institutional identity providers
4. PDF export
5. Translation support

## Get involved

- **Using Syllabrary at your institution, or evaluating it?**
  [Tell us](https://github.com/mrothlis/syllabrary/issues/new?template=adopting.yml):
  it tells the project which systems to test next.
- **Contributing**: [CONTRIBUTING.md](CONTRIBUTING.md) explains how to help,
  with or without writing code. How the code is organized is in
  [docs/architecture.md](docs/architecture.md).
- **Code of conduct**: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- **Getting help**: [SUPPORT.md](SUPPORT.md).
- **How the project is run**: [GOVERNANCE.md](GOVERNANCE.md), including how an
  institution can become a co-maintainer.
- **Citing Syllabrary**: GitHub's "Cite this repository" button, from
  [CITATION.cff](CITATION.cff).

## License

The code is under the [MIT License](LICENSE). The name "Syllabrary" and its
logo identify this project; if you publish a changed version, please give it
a different name or make clear that it is modified (see
[GOVERNANCE.md](GOVERNANCE.md#name-and-logo)).
