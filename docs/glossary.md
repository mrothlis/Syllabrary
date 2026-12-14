# Glossary

Plain-language explanations of the technical words used in Syllabrary's
documentation, in alphabetical order. If a word you met in these guides is
missing, please [open an issue](https://github.com/mrothlis/syllabrary/issues)
so it can be added.

## Admin pages

The part of Syllabrary at `/admin/` where administrators manage the syllabus
template, departments, branding, logins and other settings, in the browser.
Most day-to-day configuration happens here rather than in the
[environment file](#environment-file).

## Audit trail

A record of who did what and when: sign-ins, publishing, changes to
settings and logins. Syllabrary keeps one in its database (**Admin, Audit
events**) and also writes it to its log. See [security.md](security.md).

## Backup passphrase

A long secret phrase used to encrypt Syllabrary's backups, kept in a file on
the server. Keep a copy somewhere safe off the server: without it, nobody can
restore an encrypted backup.

## Banner

Ellucian Banner, a widely used [SIS](#sis). Syllabrary can read the course
schedule from Banner 9's public **class search** pages (the same pages a
visitor sees), with permission from whoever runs Banner at your institution.

## CI (continuous integration)

Automatic checks that run on every proposed change to Syllabrary's code: the
tests, code style, a security scan of the packages it uses, and accessibility
checks in a real browser. A change isn't merged until they pass.

## Container

A packaged copy of an application with everything it needs to run, started
by [Docker](#docker). Syllabrary's container holds the app; another holds
its database.

## CRN

Course Reference Number: the number that identifies one class section in a
term, in Banner and some other SIS products. Other systems call it a class
number or **section ID**, and Syllabrary lets you choose which name to show.
Together with the [term code](#term-code), it gives each section its own
permanent syllabus link.

## CSP

Content Security Policy: a rule the website sends to browsers saying which
scripts and styles they may run. It stops many kinds of attack. Syllabrary
sends a strict one on every page.

## CSV file

A plain-text table (comma-separated values) that a spreadsheet such as Excel
can save. When no live connection to the [SIS](#sis) is possible, Syllabrary
can read the course schedule from two CSV files exported from it, as a
fallback. CSV files are also used for one-off uploads and for downloads such
as the compliance export.

## Deep Linking

Part of [LTI 1.3](#lti-13). It lets instructors add a link to Syllabrary from
inside the [LMS](#lms)'s own "add content" menus, instead of copying and
pasting a web address.

## DNS name

The web address people type, such as `syllabus.example.edu`. Your IT
department creates it and points it at the server.

## Docker

Free software that runs [containers](#container). It is the recommended way
to run Syllabrary because one command starts the app, its database and its
HTTPS server together. **Docker Compose** is the part of Docker that starts
several containers from one file (`docker-compose.yml`). **Docker Desktop**
is the version for Windows and Mac computers, used to try Syllabrary on your
own computer.

## Environment file

The `.env` file in Syllabrary's folder on the server. Each line is one
setting, written `NAME=value`, such as `TIME_ZONE=America/Chicago`. The
helper command `sudo ./syllabrary.sh configure` writes it for you. Every
setting is listed in the [settings reference](admin-reference.md#4-settings-reference).
On cloud platforms the same settings are called **environment variables**.

## Ethos

Ellucian Ethos, an integration service for Banner and Colleague. A Syllabrary
adapter for it is planned but not yet usable.

## HSTS

HTTP Strict Transport Security: a rule that tells browsers to use only the
secure (`https://`) address of a site for a set time. Turn it on only after
HTTPS works fully, because browsers remember it.

## HTTPS and TLS certificate

HTTPS is the secure, encrypted way browsers talk to websites (the padlock).
It needs a **TLS certificate**, a file that proves the site is who it says
it is. Syllabrary's Docker setup can get one automatically from Let's
Encrypt, or use one from your IT department.

## IdP (identity provider)

Your single sign-on service: the system that checks usernames and passwords
for institutional accounts, such as Shibboleth, Microsoft Entra ID (Azure AD), ADFS,
Okta or Google. Syllabrary can use it for [SSO](#sso).

## Instructor directory

A table IT staff provide with each instructor's [SIS](#sis) ID, email, and
the ID single sign-on sends, read live (best from a [read-only view](#read-only-view))
after every schedule sync. Syllabrary uses
it to match people who sign in with [SSO](#sso) to their courses. See
[instructor-directory.md](instructor-directory.md).

## LMS

Learning management system: where courses live online, such as D2L
Brightspace, Canvas, Moodle, Blackboard or Sakai. Syllabrary links each
course to its syllabus, either with a plain link or with [LTI 1.3](#lti-13).

## LTI 1.3

Learning Tools Interoperability, version 1.3: the standard way to connect an
outside tool to an [LMS](#lms). Once your LMS administrator registers
Syllabrary, one link in the course menu opens the right syllabus in every
course, and instructors get a button to edit it. See [lms-lti.md](lms-lti.md).

## LTS (long-term support)

A version of a piece of software that gets security fixes for several years.
Syllabrary uses Django 5.2 LTS so that it can stay on one version for a long
time.

## Migration

A step that updates the structure of Syllabrary's database when a new
version needs it. Migrations run automatically when Syllabrary starts, and
are safe to run more than once.

## OIDC (OpenID Connect)

One of the two common standards for [SSO](#sso), used by Microsoft
Entra ID, Okta, Google and others. The other is [SAML](#saml).

## Read-only view

A saved query in a database that looks like a table. IT staff can create
views of the class schedule, the instructor directory and the department
table in the [SIS](#sis) database and give Syllabrary an account that can only
read them. Syllabrary then reads them directly on every nightly sync: the
recommended, live way to connect, with no files to export. See
[sis-adapters.md](sis-adapters.md#read-only-database-views-sql).

## Reverse proxy

A web server that sits in front of Syllabrary, receives visitors' requests,
handles [HTTPS](#https-and-tls-certificate), and passes the requests on.
Syllabrary's Docker setup includes one (Caddy); institutions can use their own,
such as nginx, Apache, IIS or a cloud load balancer.

## SAML

SAML 2.0, one of the two common standards for [SSO](#sso), used by
Shibboleth, InCommon, ADFS, Entra ID and others. The other is
[OIDC](#oidc-openid-connect).

## SIS

Student information system: the institutional system that holds the course schedule
(terms, sections, meeting times, instructors), such as Banner, PeopleSoft
Campus Solutions, Workday Student, Colleague or Jenzabar. Syllabrary only
**reads** the schedule from it, best live through [read-only views](#read-only-view)
or Banner's class search on a nightly sync, and never reads student records.

## SMTP relay

Your institution's server that sends email on behalf of other systems. Syllabrary
hands its emails (today, only health alerts) to it rather than sending them
to the internet itself. IT tells you its name and port and allows your
server to use it. See [Site check, email and health alerts](site-health.md#set-up-email).

## SSO

Single sign-on: people sign in with their usual institutional account instead of a
separate Syllabrary password. Syllabrary supports [SAML](#saml) and
[OIDC](#oidc-openid-connect). See [single-sign-on.md](single-sign-on.md).

## Superuser

An administrator account with every permission, used to set Syllabrary up
and as a "break-glass" way in if single sign-on stops working.

## Term code

The short code your [SIS](#sis) uses for a term, such as `202702` in Banner
or `2027SP` elsewhere. It appears in each section's permanent link.

## Virtual machine (VM)

A server that runs as software on shared hardware, on your own servers or in a cloud.
For most institutions, "ask IT for an Ubuntu Server 24.04 virtual machine" is
the first step of installing Syllabrary.

## WCAG 2.1 AA

The Web Content Accessibility Guidelines, version 2.1, level AA: the
accessibility standard most colleges and public bodies are required to meet.
Syllabrary is built to meet it; see the
[accessibility conformance report (draft)](accessibility.md).
