# Syllabrary documentation

Syllabrary is free, open-source software for writing syllabi and publishing
them in a searchable public library, with one permanent link per class
section for the LMS. These guides are written for people with little
systems experience: plain words, every step spelled out. Technical words are
explained in the [glossary](glossary.md).

## Where to start

Read in this order, stopping when you have what you need.

| If you are… | Read first | Then |
|---|---|---|
| **1. Deciding whether to adopt it** (provost, registrar, dean, CIO) | [For decision makers](adopting.md): what it does and stores, hosting, staff time, support, a pilot plan and the offices to involve | [For IT leaders](for-it-leaders.md) (who does what in dev, test and production, hours, security, risks), the [feature tour](feature-guide.md), [security and privacy](security.md) and the [accessibility report (draft)](accessibility.md) |
| **2. Installing it** (IT staff, or whoever runs the server) | [Install Syllabrary: choose your setup](INSTALL.md), then one install guide from top to bottom | [Set up Syllabrary for your institution](install/set-up.md) |
| **3. Running it** (the Syllabrary administrator) | [Set up Syllabrary for your institution](install/set-up.md) | [Administration and configuration reference](admin-reference.md), with [every setting](admin-reference.md#4-settings-reference) |
| **4. Teaching with it** (faculty, chairs, department staff) | The [feature tour](feature-guide.md): every screen, with screenshots | [Who can work on a syllabus](access.md), [versions](versions.md) |
| **5. Changing the code** (developers) | [Architecture](architecture.md) and [CONTRIBUTING.md](../CONTRIBUTING.md) | [Course schedule adapters](sis-adapters.md#writing-your-own-adapter) |

Want to look first? [Try it on your own Windows or Mac computer](install/linux-docker.md#appendix-a-try-it-on-your-own-windows-or-mac-computer)
with fictional data, in about 20 minutes.

## Deciding

| Guide | What it covers |
|---|---|
| [For decision makers](adopting.md) | A one-page brief: what it does, what it stores, where it runs, staff time, security and accessibility status, license and cost, support, a suggested pilot and a checklist of offices to involve. |
| [For IT leaders](for-it-leaders.md) | For a CIO or IT director: who does what in each environment (a responsibility matrix), setup, monthly and per-term hours, the security posture, the maintenance calendar, updates and rollback, what happens if the maintainer is unavailable, and what is still untested. |
| [Feature tour](feature-guide.md) | What students, faculty, chairs and administrators see and do, with screenshots. |

## Installing

| Guide | For | What it covers |
|---|---|---|
| **[Choose your setup](INSTALL.md)** | Whoever sets up the server | Pick where it runs and which database, then follow one guide from top to bottom. |
| [Linux server with Docker](install/linux-docker.md) (recommended) | Any Linux VM, on premises or in any cloud | Every step from an empty server to a live site: HTTPS, first login, schedule, faculty logins, LMS links, backups, updates, troubleshooting, removal. Also trying it on your own Windows or Mac computer. |
| [Linux server without Docker](install/linux-service.md) | Linux where Docker isn't allowed | Python, systemd and nginx, set up by one script. |
| [Windows Server with IIS](install/windows-iis.md) | Windows shops | IIS, HttpPlatformHandler and an install script. |
| [Azure](install/azure.md), [AWS](install/aws.md), [Google Cloud](install/google-cloud.md) | Institutions that use these clouds, or have no server to spare | A VM with the Linux guide, or the cloud's own container service with its managed database. Azure also has a **Deploy to Azure** button: no server to run, about 15 minutes in the portal. |
| [Databases](install/databases.md) | Using PostgreSQL, SQL Server, Azure SQL, MySQL or MariaDB that IT runs | Connection addresses, what to ask the database team, drivers. |

## Setting up and running

| Guide | What it covers |
|---|---|
| [Set up Syllabrary for your institution](install/set-up.md) | After any install: branding, template, schedule, faculty logins, LMS links, sign-on and the go-live checklist. |
| [Administration and configuration reference](admin-reference.md) | How the pieces fit, **every setting**, your own container platform or web server, branding, templates, departments, scheduled jobs, backups, upgrades, monitoring, security and go-live checklists. |
| [Templates and shared sections](templates.md) | Building the syllabus template, locked policy text, college and department wording. |
| [Importing existing syllabi](importing.md) | Turning a folder of Word and PDF syllabi into drafts. |
| [Connections and the data map](connections.md) | One page for every connection (schedule, directory, departments, sign-in, LMS, email, jobs): status, last run, run now, CSV upload as a fallback, settings an administrator can change without a restart, and a field-level map of where data comes from and goes. |
| [Site check, email and health alerts](site-health.md) | The Site check page (green, yellow or red for each setting and job), setting up email with your IT department, and the hourly job that emails administrators when a sync or backup fails or the certificate is about to expire. |
| [Start a new term](new-term.md) | The checklist administrators work through each term, with the live status of each step. |
| [Running Syllabrary: environments, updates and patches](operations.md) | Dev, test and production copies, refreshing test from production (with anonymizing), automatic weekly updates that back up first and roll back by themselves, the smoke test, who patches each layer, and the maintenance calendar. |
| [The IT kit](it-kit/README.md) | Ready-made paperwork to adopt as it is: a change request for term updates, security questionnaire answers (HECVAT Lite areas) as a spreadsheet, a yearly restore test, an alert card for on-call, and a first-week checklist. |
| [Releases and supported versions](releases.md) | Version numbers, release timing, the signed release image and its weekly rebuild, how to check a signature, and how long a version gets fixes. |

## Connecting institutional systems

| Guide | What it covers |
|---|---|
| [Course schedule (SIS) adapters](sis-adapters.md) | Connecting the schedule live: read-only views of any SIS (with the request for IT and an example Banner view), Banner 9 class search; the schedule columns; CSV files as the fallback; Ethos (planned); and writing your own adapter. |
| [LMS links and LTI 1.3](lms-lti.md) | Plain section links, and registering Syllabrary in D2L Brightspace, Canvas, Moodle, Blackboard or Sakai, with a way to rehearse on a free test platform. |
| [Single sign-on](single-sign-on.md) | Letting faculty sign in with their institutional account (SAML 2.0 or OpenID Connect): the request to send your identity team, settings for Shibboleth, ADFS, Entra ID, Okta and Google, roles, troubleshooting. |
| [Instructor emails](instructor-emails.md) | Adding institutional emails when the schedule doesn't include them. |
| [Instructor directory](instructor-directory.md) | A table from IT staff (best a read-only database view or web address; a CSV file as the fallback) that matches each instructor's SIS ID, email and sign-in ID, refreshed with every sync. |

## Using it

| Guide | What it covers |
|---|---|
| [Feature tour](feature-guide.md) | Every screen, by role, with screenshots. |
| [Who can work on a syllabus](access.md) | Co-instructors, sharing with a TA, department editors and approvers, end dates, reassigning syllabi when someone leaves. |
| [Versions and the public archive](versions.md) | How every published version is kept and shown. |
| [Compliance dashboard](compliance.md) | Which sections have a syllabus, by department, with CSV export. |
| [Faculty CVs](faculty-cvs.md) | The optional public CV pages. |

## Security and accessibility

| Guide | What it covers |
|---|---|
| [Security, privacy and operations](security.md) | What is stored, who can do what, security headers, the audit trail, secrets, backups, dependencies, the container, and what the operator is responsible for. |
| [Accessibility conformance report (draft)](accessibility.md) | WCAG 2.1 A and AA, criterion by criterion, with what was tested and what still needs a person to check. |
| [Reporting a vulnerability](../SECURITY.md) | How to report a security problem privately. |

## Reference

| Guide | What it covers |
|---|---|
| [Settings reference](admin-reference.md#4-settings-reference) | Every setting, its default and what it does. |
| [Glossary](glossary.md) | Technical words in plain language. |
| [Architecture](architecture.md) | How the code is organized and why, and the quality checks every change goes through. |
| [Changelog](../CHANGELOG.md) | What changed in each version, with upgrade notes. |

## Project

| Page | What it covers |
|---|---|
| [Contributing](../CONTRIBUTING.md) | How to help, with or without code; development setup; the docs website. |
| [Getting help](../SUPPORT.md) | Where to ask, and what to expect (community support, no SLA). |
| [Governance](../GOVERNANCE.md) | Who maintains Syllabrary, how decisions are made, and how an institution can become a co-maintainer. |
| [Code of conduct](../CODE_OF_CONDUCT.md) | How everyone in the project treats each other. |
