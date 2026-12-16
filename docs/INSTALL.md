# Install Syllabrary: choose your setup

Syllabrary runs on whatever your IT department already supports. Pick the
row that matches it, then follow that guide from top to bottom. Each one is
written for someone with little systems experience: every command is spelled
out, with what you should see after it.

> **New to these words?** [Docker](glossary.md#docker),
> [virtual machine](glossary.md#virtual-machine-vm), [SIS](glossary.md#sis),
> [LMS](glossary.md#lms), [SSO](glossary.md#sso) and the rest are explained
> in plain language in the [glossary](glossary.md). Deciding whether to
> adopt Syllabrary at all? Start with [For decision makers](adopting.md),
> and for what it asks of IT staff, [For IT leaders](for-it-leaders.md).

## 1. Where will it run?

| Your IT department runs… | Guide | Tested by the project |
|---|---|---|
| **Linux virtual machines** (any institution, any cloud VM) | **[Linux server with Docker](install/linux-docker.md)**: recommended. One helper command does setup, HTTPS, backups and updates. | Yes, start to finish on a fresh Ubuntu 24.04 server |
| Linux, but Docker isn't allowed | [Linux server without Docker](install/linux-service.md): Python, systemd and nginx | Yes, start to finish on a fresh Ubuntu 24.04 server |
| **Windows Server and IIS** | [Windows Server with IIS](install/windows-iis.md) | The app parts yes; the IIS steps not yet on a real Windows Server |
| **Microsoft Azure** | [Azure](install/azure.md): Container Apps, or an Azure VM with the Linux guide | Container settings yes; not yet on a real Azure account |
| **Amazon Web Services** | [AWS](install/aws.md): a Lightsail or EC2 VM with the Linux guide, or ECS Express Mode | VM route yes (it is the Linux guide); ECS not yet on a real account |
| **Google Cloud** | [Google Cloud](install/google-cloud.md): Cloud Run, or a VM with the Linux guide | Container settings yes; not yet on a real account |
| Kubernetes or another container platform | [Administration reference: your own container platform](admin-reference.md#option-b-your-own-container-platform) | Container image yes |
| Want to look first, on your own PC or Mac | [Try it on Windows or Mac with Docker Desktop](install/linux-docker.md#appendix-a-try-it-on-your-own-windows-or-mac-computer), or on a Windows PC [without Docker or IIS](install/windows-iis.md#appendix-try-it-on-a-windows-10-or-11-pc-no-iis-no-docker) | Windows without Docker: yes, on Windows 11 with Python 3.14 |

If you're unsure, ask IT for **an Ubuntu Server 24.04 virtual machine** and use
the first guide. Every cloud and every institution virtualization platform can
provide one, and it is the path the project tests most.

## 2. Which database?

| Database | Use it when | Guide |
|---|---|---|
| **PostgreSQL** (included) | You have no preference. The Linux guides install it for you. | Nothing extra to do |
| PostgreSQL run by IT, or a cloud one | IT or the cloud provides it | [Databases](install/databases.md#postgresql) |
| **Microsoft SQL Server** or Azure SQL | Your institution standardizes on SQL Server, often with Windows | [Databases](install/databases.md#microsoft-sql-server-and-azure-sql) |
| MySQL or MariaDB | Your institution standardizes on MySQL | [Databases](install/databases.md#mysql-and-mariadb) |

PostgreSQL is tested automatically on every change. Microsoft SQL Server
2022 and MySQL 8.4 have passed the project's full test suite, run by hand.
MariaDB uses the MySQL driver but has not been tested separately. (SQLite,
used when no database is set, is for trials only.)

## 3. After it is running

Every setup then continues the same way: branding, the syllabus template,
the course schedule, faculty logins, LMS links, single sign-on and the
go-live checklist. The Linux-with-Docker guide includes these steps; every
other guide links to **[Set up Syllabrary for your institution](install/set-up.md)**.

Single sign-on (SAML 2.0 such as Shibboleth or ADFS, or OpenID Connect
such as Microsoft Entra ID, Okta or Google) is covered in
**[Single sign-on](single-sign-on.md)**, with the optional
**[instructor directory](instructor-directory.md)** IT staff can provide (best
as a read-only view, read live after every sync) so each person who signs in
gets their own courses, the optional **[department table](departments.md)**
(also best as a view) for grouping courses by department, and
linking from your LMS (D2L
Brightspace, Canvas, Moodle, Blackboard or Sakai) in
**[LMS links and LTI 1.3](lms-lti.md)**. Every setting is listed in the
[settings reference](admin-reference.md#4-settings-reference).

## 4. Keeping it running

[Running Syllabrary](operations.md) covers what comes after go-live: a test
copy next to production (the same release image, different settings),
refreshing it from production, updates that back up, check the site and roll
back by themselves, who patches each layer, and the maintenance calendar.
[Releases](releases.md) says how versions are published and how long each
gets fixes.

## What every setup needs

- A web address (DNS name) such as `syllabus.example.edu` and an HTTPS
  certificate. Every guide explains how to get one.
- A live connection to the course schedule: two read-only views of your SIS
  that IT staff create (any SIS whose database they can query), or Banner
  9's public class search with permission from whoever runs Banner. A CSV
  export from your SIS is the fallback when neither is possible.
- Ideally a second, smaller server (or VM) for a **test copy**, where each
  update is tried first ([Running Syllabrary](operations.md#dev-test-and-production)).
- Your institution's approvals for new software and hosting (security,
  accessibility, records, and contract or purchasing review). Start these
  early.
