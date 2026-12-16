# Set up Syllabrary for your institution

Do this once Syllabrary is running and you can open it in a browser, whichever
install guide you followed. (The [Linux server with Docker](linux-docker.md)
guide has these same steps built in, with its own commands.)

## Contents

- [Running a command on your setup](#running-a-command-on-your-setup)
- [1. Create your administrator login](#1-create-your-administrator-login)
- [2. Make it look like your institution](#2-make-it-look-like-your-institution)
- [3. Load your course schedule](#3-load-your-course-schedule)
- [4. Give faculty their logins](#4-give-faculty-their-logins)
- [5. Import existing syllabi (optional)](#5-import-existing-syllabi-optional)
- [6. Link syllabi from your LMS](#6-link-syllabi-from-your-lms)
- [7. Single sign-on](#7-single-sign-on)
- [7a. Email and health alerts](#7a-email-and-health-alerts)
- [8. Go-live checklist](#8-go-live-checklist)

## Running a command on your setup

A few steps run a Syllabrary command, written in this guide as
`python manage.py SOMETHING`. Type it the way your setup needs:

| Your setup | Type this instead of `python manage.py` |
|---|---|
| Linux with Docker | `sudo ./syllabrary.sh manage` (from `/opt/syllabrary`) |
| Linux without Docker | `sudo syllabrary-manage` |
| Windows Server | `C:\Syllabrary\deploy\windows\manage.cmd` (in an administrator PowerShell) |
| Azure Container Apps | See [Running commands in Azure](azure.md#running-a-command) |
| Google Cloud Run | See [Running commands in Google Cloud](google-cloud.md#running-a-command) |
| AWS ECS Express Mode | See [Running commands on ECS](aws.md#running-a-command) |

For example, `python manage.py createsuperuser` becomes
`sudo syllabrary-manage createsuperuser` on Linux without Docker.

**Changing a setting** means editing your setup's settings: the `.env` file
on a server (then restarting Syllabrary), or the environment variables of
your cloud service. Each install guide says how. Every setting is explained
in [the settings reference](../admin-reference.md#4-settings-reference).

## 1. Create your administrator login

Skip this if your install guide already had you create one (the cloud
guides do it with the `DJANGO_SUPERUSER_USERNAME` and
`DJANGO_SUPERUSER_PASSWORD` settings).

```sh
python manage.py createsuperuser
```

It asks for a **username**, an **email address** (optional; press Enter to
skip) and a **password**, twice. Nothing shows while you type the password.
Use a long, strong one.

**You should see** `Superuser created successfully.` Go to your web address
followed by `/admin/` (for example `https://syllabus.example.edu/admin/`) and
sign in. **You should see** **Site administration**.

> Sign in only once HTTPS works (the padlock shows). Sign-in cookies are
> HTTPS-only, so signing in over plain `http://` fails with a "CSRF" error.

Syllabrary loads a starter syllabus template the first time it starts, so
there is a template to edit already
([templates.md](../templates.md#the-starter-template)).

New syllabi start with the course's catalog description and learning
outcomes from the schedule. Drafts made before those were loaded can be
filled in with `python manage.py prefill_drafts`; it only fills blank
sections, and on a new install with no drafts it has nothing to do.

## 2. Make it look like your institution

After you sign in, **My syllabi** shows a **Get started** card: a checklist
of the steps below that ticks itself off as you finish each one. Its links
take you to the right place. You can open the full checklist any time from
**Get started** in the menu.

All in the browser, in the admin (`/admin/`):

1. **Site settings.** Choose **Site settings**, then the one entry in the
   list (at first named **Syllabus Library**). Fill in the institution name
   and site title. For a logo, either upload one under **Upload a logo** (a
   PNG, JPEG or WebP picture up to 1 MB) or give the address of one hosted
   elsewhere, and fill in **logo alt text** (what a screen reader says, such
   as "Example University logo"). Pick a header color: the hint under the
   color box shows whether white text on it is readable (it needs a contrast
   of at least 4.5:1). Add the footer text and a **help contact** (who
   faculty should ask when they forget their password; it also appears on
   the faculty Help page and quick start). Set **Name for a
   section ID** to what your students call a class section's number (leave
   `CRN` if you use Banner), and **Learning management system** to your
   LMS. **Save**.
2. **Syllabus template.** Choose **Syllabus templates**, then the starter.
   Rename, add or remove sections; mark sections **required**; put approved
   policy wording in **locked** sections so it appears on every syllabus.
3. **Colleges and departments (optional).** Best is a live connection: IT
   staff provides the official department table as a read-only view, read after
   every schedule sync ([departments.md](../departments.md)). With Banner,
   departments and colleges also fill themselves in from the course catalog
   until then. To fix anything, open **Get started**, then **Departments**:
   add departments, give each its subject prefixes (such as `ENGL, WRIT`),
   move single courses, or, as a fallback, upload a CSV.
   Choose chairs in **Admin, Departments**. Without departments everything
   still works; you only miss the per-department compliance view, chairs, and
   department-wide shared text.
4. **Shared sections.** Add wording a college or department wants on all
   its syllabi.

More detail: [administration reference](../admin-reference.md#8-brand-it)
and [templates.md](../templates.md).

## 3. Load your course schedule

**Use course schedule data only. Never load student records.**

Connect the schedule **live** if you can: Syllabrary then reads it straight
from your student information system (SIS) every night, with nothing to
export or upload. CSV files are the fallback.

| Way | Good for | Works on |
|---|---|---|
| [Read-only views of your SIS (recommended)](#read-only-views-of-your-sis-recommended) | Any SIS whose database IT staff can query (Banner, Colleague, PeopleSoft, Jenzabar and others) | Every setup |
| [Banner 9 public class search](#banner-9-public-class-search) | Ellucian Banner 9, with no database account needed | Every setup |
| [Fallback: files in a folder, synced nightly](#fallback-files-in-a-folder-synced-nightly) | An SIS with no direct connection possible | Servers (Linux, Windows) |
| [Fallback: upload files in the browser](#fallback-upload-files-in-the-browser) | A pilot before any connection exists, or a one-off fix | Every setup |

All four use the same columns, listed in
[sis-adapters.md](../sis-adapters.md#the-schedule-columns).

### Read-only views of your SIS (recommended)

1. Send the team that runs your SIS the ready-made request in
   [sis-adapters.md, Step 1](../sis-adapters.md#step-1-send-the-request-to-your-it-department).
   It asks for two read-only views, `syllabrary_terms` and
   `syllabrary_sections`, and an account that can read only those; the same
   page has an example Banner view for them.
2. Change these settings with IT's details (your install guide says how;
   keep the password secret), then restart:

   ```ini
   SIS_ADAPTER=sql
   SIS_DATABASE_URL=oracle://syllabrary_ro:PASSWORD@db.example.edu:1521/PROD
   ```

   Install the database driver once: `oracle` for Banner, `sqlserver` or
   `mysql` for those databases (PostgreSQL needs nothing). The command for
   each setup is in
   [the instructor directory guide, Step 3](../instructor-directory.md#step-3-put-the-settings-in-syllabrary).
3. Test it, then load the schedule:

   ```sh
   python manage.py sync_sis --list-terms
   python manage.py sync_sis
   ```

   **You should see** one line per term, then `Synced 2 terms and 1250
   sections: 1250 new, 0 changed, 0 no longer listed.` (your numbers). A
   refused password, a firewall or a missing column is reported in plain
   words.
4. Turn on the nightly sync your install guide describes. From then on the
   top menu shows **Schedule sync** instead of **Import schedule**: when the
   last sync ran, whether it worked, and what changed. Set `SIS_SYNC_TIME` to
   the time of your nightly sync (for example `02:15`) so it can also show
   the next run and warn you if one is missed.

Ask IT for the [instructor directory](../instructor-directory.md) and
[department table](../departments.md) views at the same time; the same
account can read all of them.

### Banner 9 public class search

This reads Banner's public **Browse Classes** pages. It needs no database
account, so it is a quick way to connect Banner while IT works on views. It
never signs in and never reads student data. **Get written approval from whoever runs your
Banner first.**

1. Open your Banner **Browse Classes** page. Its address looks like
   `https://banner.example.edu/StudentRegistrationSsb/ssb/term/termSelection?mode=search`.
   Keep the part up to and including `StudentRegistrationSsb`.
2. Change these settings (your install guide says how), then restart:

   ```ini
   SIS_ADAPTER=banner_ssb
   BANNER_SSB_URL=https://banner.example.edu/StudentRegistrationSsb
   BANNER_SSB_DESCRIPTIONS=true
   BANNER_SSB_OUTCOMES=true
   BANNER_SSB_SNAPSHOT_DIR=DATA-FOLDER/banner
   ```

   `BANNER_SSB_DESCRIPTIONS` and `BANNER_SSB_OUTCOMES` also copy each
   course's catalog description and learning outcomes; leave them out if you
   don't want them. `BANNER_SSB_SNAPSHOT_DIR` makes each sync save Banner's
   data in a folder first and import from that saved copy, so a dropped
   connection never loses work. Replace `DATA-FOLDER` with your setup's data
   folder:

   | Setup | Line |
   |---|---|
   | Linux with Docker | `BANNER_SSB_SNAPSHOT_DIR=/data/banner` |
   | Linux without Docker | `BANNER_SSB_SNAPSHOT_DIR=/opt/syllabrary/data/banner` |
   | Windows | `BANNER_SSB_SNAPSHOT_DIR=C:\Syllabrary\data\banner` |
3. List the terms Banner offers, then sync the ones you need:

   ```sh
   python manage.py sync_sis --list-terms
   python manage.py sync_sis --term 202702
   ```

   It prints its progress. The first sync takes roughly 40 minutes per
   1,000 courses, because it waits a second between requests to be gentle
   on Banner. A dropped connection is tried again by itself; if the sync
   still stops, run it again and it picks up where it stopped. Later syncs
   take a minute or two, and a plain `python manage.py sync_sis` refreshes
   every term you have synced this way.

   With Banner, the top menu shows **Schedule sync** instead of **Import
   schedule**. Open it to see when the last sync ran, whether it worked, what
   changed, and when each term was last saved from Banner. Set
   `SIS_SYNC_TIME` to the time of your nightly sync (for example `02:15`) so
   it can also show the next run and warn you if one is missed.
4. Departments and colleges come from Banner's course catalog by themselves:
   every `sync_sis` reads it afterwards and adds any subject that has no
   department yet. To do it now (or see what it would add with `--dry-run`):

   ```sh
   python manage.py sync_departments --term 202702
   ```

   It only fills gaps, and never changes chairs or anything placed on the
   **Departments** page. Check that page for subjects that still need a
   department. If your Banner's catalog search is closed, ask IT for the
   official table ([departments.md](../departments.md)), add departments by
   hand on the Departments page, or leave them out: everything else works
   without departments.

Banner's public search usually shows an email for only some instructors (on
one institution, 66 of 400). Ask IT for the
[instructor directory](#the-instructor-directory-recommended-with-single-sign-on),
or add them once (step 4 below), before creating faculty logins.

### Fallback: files in a folder, synced nightly

Only when no direct connection is possible. It still runs by itself every
night, from files your SIS exports.

Put `terms.csv` and `sections.csv` in the schedule folder and set
`SIS_CSV_DIR` to it:

| Setup | Schedule folder |
|---|---|
| Linux with Docker | `/opt/syllabrary/data/schedule` (already set) |
| Linux without Docker | `/opt/syllabrary/data/schedule` (already set) |
| Windows Server | `C:\Syllabrary\data\schedule` (already set) |

Then load them:

```sh
python manage.py sync_sis
```

**You should see** `Synced 2 terms and 1250 sections: 1250 new, 0 changed,
0 no longer listed.` Ask IT to drop fresh copies there each night, and turn
on the nightly sync your install guide describes. If a sync prints a
`Warning:` line about sections it kept listed, check the export; if those
sections really were canceled, run `python manage.py sync_sis --allow-drop`.

After the first sync, the **Import schedule** menu item becomes **Schedule
sync**, as with a live connection.

### Fallback: upload files in the browser

For a pilot before any connection exists, or to correct something before
the next sync. With a live connection, the next sync replaces what you
upload for the terms it covers, so fix the data in the SIS too.

Sign in as administrator, choose **Import schedule** in the top menu (or,
once a sync has run, **Schedule sync**, then **Manual upload**), choose
your `terms.csv` and `sections.csv`, then **Import**. **You should see**
`Imported 2 terms and 1250 sections: 1250 new, 0 changed, 0 no longer
listed.` (your numbers). Excel can make the files: **File, Save As, CSV
UTF-8**; working examples are in [`sample_data`](../../sample_data). Uploading again later updates what changed and
deletes nothing. Only the terms in `terms.csv` are changed. If an upload
leaves out more than a fifth of a term's sections, they stay listed and you see
a warning; tick **Mark missing sections as no longer listed** and upload again
if they really were canceled.

## 4. Give faculty their logins

With [single sign-on](#7-single-sign-on), faculty sign in with their
institutional account and you can skip most of this. Otherwise:

1. **Emails.** Logins are named after each instructor's email. If your
   schedule had no emails, the best fix is the
   [instructor directory](#the-instructor-directory-recommended-with-single-sign-on)
   from IT staff, read live after every sync. As a one-off fallback, import
   them from a CSV with the columns `external_id,name,email`
   ([instructor-emails.md](../instructor-emails.md)):

   ```sh
   python manage.py import_instructor_emails PATH/TO/emails.csv --dry-run
   python manage.py import_instructor_emails PATH/TO/emails.csv
   ```

   On a server, put the file in the `data/import` folder first (on Linux
   with Docker the path is then `/data/import/emails.csv`). On a cloud
   service, upload it with the method in your guide's "Running a command"
   section.
2. **Logins.** In the admin, choose **Instructors**, tick the instructors,
   choose **Create logins for selected instructors** from the **Action**
   list, then **Go**. The passwords appear once; send each person theirs
   through a channel your institution approves for passwords.

## 5. Import existing syllabi (optional)

To turn last term's Word and PDF syllabi into drafts, put the folder in
`data/import` on the server, then do a dry run and read its report:

```sh
python manage.py import_syllabi PATH/TO/syllabi --term 202702 --report PATH/TO/report.csv
python manage.py import_syllabi PATH/TO/syllabi --term 202702 --owner YOUR-ADMIN-USERNAME --commit
```

Files are matched to sections by the 5-digit CRN in the file name. Details:
[importing.md](../importing.md). This is easiest on a server; on a cloud
service, run it from a computer that can reach the database (ask for help on
the project's GitHub page).

## 6. Link syllabi from your LMS

1. **Plain links, no setup.** Each section has a permanent address,
   `https://YOUR-ADDRESS/s/TERM-CODE/CRN/`. Faculty copy it from **My
   syllabi** into their course.
2. **LTI 1.3**, with your LMS administrator: one registration gives every
   course a syllabus link and gives instructors a one-click way into the
   editor. Open **LMS setup** in the top menu and follow
   [lms-lti.md](../lms-lti.md). LTI needs HTTPS.

## 7. Single sign-on

Syllabrary signs people in with your institutional account system using SAML 2.0
(Shibboleth, InCommon, ADFS, Entra ID) or OpenID Connect (Microsoft Entra
ID, Okta, Google). **[Single sign-on](../single-sign-on.md)** lists every
setting, the request to send your identity team, and notes for each
provider.

Things that differ by setup:

- **The addresses your identity team needs** are built from your web
  address, for example `https://YOUR-ADDRESS/sso/saml/campus/metadata/`.
  They only come out as `https://` when `DJANGO_BEHIND_HTTPS_PROXY=true`
  and the web server in front says the request arrived over HTTPS. All the
  install guides set this up; if your identity team sees `http://` in the
  metadata, check that setting first.
- **A SAML certificate file** (only if your identity provider has no
  metadata address) goes in the `data` folder: `data/sso/idp-certificate.pem`
  on a server, which the app sees as `/data/sso/...` with Docker or
  `/opt/syllabrary/data/sso/...` without. On cloud services, prefer the
  metadata address so no file is needed.
- **Secrets** such as the OpenID Connect client secret go in `.env` on a
  server, or in your cloud's secret store (each cloud guide shows how).

### The instructor directory (recommended with single sign-on)

If your schedule doesn't have every instructor's institutional email (Banner's
public class search often doesn't), ask IT staff for the **instructor
directory**: a table of each instructor's SIS ID, email, and the ID single
sign-on sends, best as a read-only database view or a web address that
Syllabrary reads directly (a nightly CSV file is the fallback). Syllabrary reads it after every schedule sync and uses it to give each
person who signs in their own courses.
**[Instructor directory](../instructor-directory.md)** has the request to
send IT (which columns, how often, which sign-in attribute to release), an
example Banner view, the settings, and how to test it with
`python manage.py sync_directory --check`.

### The department table (recommended)

For the most accurate grouping, IT staff can provide an official
**department table** (subject, course number, department, college) the same
way: a read-only database view or a web address, with a nightly CSV file as
the fallback. Until then, departments and colleges come from Banner's public
course catalog by themselves. Each schedule sync reads it after the schedule; it only fills
gaps, so changes made on the **Departments** page stay.
**[Departments](../departments.md)** has the request to send IT, an example
Banner view, the settings, and how to test it with
`python manage.py sync_departments --dry-run`.

Things that differ by setup:

- **A database view** needs its driver: with Docker, add
  `DATABASE_DRIVERS=oracle` (Banner), `sqlserver` or `mysql` to `.env` and
  restart; without Docker or on Windows, install it into Syllabrary's Python
  environment (the exact command for each setup is in the guide's Step 3).
- **Fallback, a CSV file on the server,** goes in the `data` folder, for example
  `data/directory/instructors.csv`, which the app sees as
  `/data/directory/instructors.csv` with Docker or
  `/opt/syllabrary/data/directory/instructors.csv` without. On Windows, use
  the full path, such as `C:\Syllabrary\data\directory\instructors.csv`.
  On cloud services, use a web address or a database view instead.

## 7a. Email and health alerts

Syllabrary can email your administrators when something goes wrong: a
schedule sync or backup fails, the HTTPS certificate is about to expire, a
database update is waiting, or the audit trail was changed. It sends through
your institution's mail relay, so this needs one request to IT.

1. Send IT the request in
   [Set up email](../site-health.md#set-up-email): the relay's name and port,
   permission for this server to send, and an approved sender address.
2. Add their answers to your settings (`EMAIL_HOST`, `EMAIL_PORT`,
   `DEFAULT_FROM_EMAIL`, and `ALERT_EMAILS` for who gets alerts), then
   restart.
3. Open **Site check** in the menu and press **Send a test email**.
4. Make sure the hourly `check_health` job is scheduled. Your install guide's
   nightly jobs step covers it ([which step](../site-health.md#schedule-the-health-alerts-job)).

Then look at the rest of the **Site check** page. Fix anything red; each
item links to how.

Finally, open **Connections** in the menu. It shows every connection you set
up above (schedule, instructor directory, departments, sign-in, LMS, email
and the scheduled jobs) on one page, with its last run, a **Run now** button
where that is safe, settings you can adjust later without a restart, and CSV
uploads as a fallback for when a connection can't be live. **Open the data map** shows where each field ends up, which is useful
for your data inventory and security review
([Connections and the data map](../connections.md)). To let another
administrator use it, give them the **Can see and manage connections**
permission.

Each term after that, use **Start a new term** (from **Get started**), a
checklist from loading the schedule to following progress
([Start a new term](../new-term.md)).

## 8. Go-live checklist

**Security and privacy**

- [ ] The site opens at its real address with a padlock and no warning.
- [ ] `https://YOUR-ADDRESS/healthz` says `ok`.
- [ ] Administrators are few, each with a strong password; chairs are not
      administrators.
- [ ] Only course schedule data is loaded; no student records.
- [ ] If you use the instructor directory, its database account (or web
      address key, or file share) can read only the directory, and the
      **Instructor directory** page shows no instructors left to match.
- [ ] The **Departments** page shows no subject without a department (if you
      use departments), and a department table account, if any, can read
      only that view.
- [ ] The schedule's database account, if any, can read only its two views.
- [ ] Banner class search use, if any, is approved in writing.
- [ ] The compliance CSV export (it includes instructor emails) stays inside
      the institution.
- [ ] Database backups run nightly, are kept off the server, and a restore
      was tested.
- [ ] Email works (a test email arrived) and the hourly health check is
      scheduled ([Site check, email and health alerts](../site-health.md)).
- [ ] The **Site check** page (menu: **Site check**) shows nothing red, and
      its **Version and environment** item says `production`.
- [ ] `python manage.py smoke_test --url https://YOUR-ADDRESS` passes.
- [ ] You know how you will update and go back, and how each layer gets its
      security patches ([Running Syllabrary](../operations.md)); someone
      watches the repository's releases and security advisories.
- [ ] Ideally, a test copy (`SYLLABRARY_ENVIRONMENT=test`) for trying each
      update first.
- [ ] The **Connections** page shows each connection you use as Working, and
      only the people who should can open it.
- [ ] Your institution's software, security, accessibility and records
      reviews are complete.
- [ ] If you set `DJANGO_SUPERUSER_PASSWORD` to create the first admin,
      remove it from the settings now.

**Content**

- [ ] Site settings, template, colleges, departments, chairs and shared
      sections entered.
- [ ] The schedule is connected live (read-only views or Banner class
      search; files only if neither is possible); current and next terms
      loaded; nightly sync on.
- [ ] Faculty can sign in (single sign-on, LMS, or logins sent).
- [ ] Decided on review before publishing and on faculty CVs (both in
      **Site settings**).
- [ ] A short how-to sent to faculty: print or save your site's one-page
      quick start (**Help** in the menu, then **One-page quick start**), and
      reuse screenshots from the [feature guide](../feature-guide.md).
