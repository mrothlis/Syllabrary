# Connections and the data map

The **Connections** page (menu: **Connections**, address `/manage/connections/`)
puts every system Syllabrary exchanges data with in one place:

- the **class schedule** from your student information system (a read-only
  database view, Banner class search, or CSV files as a fallback),
- the **instructor directory** from IT staff (a database view or web
  address, or a CSV file as a fallback),
- **departments and colleges** (the official department table from IT staff
  or your SIS catalog; see [Departments](departments.md)),
- **single sign-on** (SAML or OpenID Connect),
- your **LMS** (LTI 1.3 connections and plain links),
- **email** through your institution's mail relay, used for health alerts,
- the **scheduled jobs** your server runs.

For each one it shows whether it is working, when it last ran, and the last
error. From there you can run it now (where that is quick and safe) and change
the settings that are safe to change from a web page. Each connection is meant
to run by itself, live from institutional systems on the nightly sync; uploading a
CSV file is there as a fallback, for when no direct connection is possible or
for a one-off fix. The **data map** shows, field by field, where every
piece of data comes from and where it goes.

![The Connections page, with one card per connection](screenshots/guide/admin-connections.jpg)

## Contents

- [Who can use it](#who-can-use-it)
- [What each connection shows](#what-each-connection-shows)
- [Run now](#run-now)
- [Fallback: upload a CSV file](#fallback-upload-a-csv-file)
- [Change a setting](#change-a-setting)
- [Read-only settings](#read-only-settings)
- [Scheduled jobs](#scheduled-jobs)
- [The data map](#the-data-map)
- [Every setting you can change here](#every-setting-you-can-change-here)

## Who can use it

- **Superusers** can use everything on these pages.
- **Other administrators** (staff accounts) can use the pages only if they
  have the permission **Can see and manage connections**. Give it in the admin
  under **Users** (or a **Group**): *syllabrary | connection setting | Can see
  and manage connections*. They can run, upload and change settings, except
  the settings that decide who can sign in or which account a sign-in gets
  (allowed domains and groups, administrator groups, attribute names, and the
  directory columns used to match sign-ins). Those are shown to them
  read-only; only a superuser can change them.
- Everyone else gets "Permission denied".

## What each connection shows

Each card on the Connections page, and the top of each connection's own page,
shows:

- **Status**: Working, Check this, Needs fixing, or Not in use. Where the
  [Site check](site-health.md) already tests a connection (schedule sync,
  sign-in, email, the health job), the Connections page uses the same test.
- **Last run**: when the connection last did something and how it went: the
  last schedule sync or upload, directory refresh, department table read or
  upload, single sign-on (or refused
  sign-in), LMS launch (or refused launch), alert email, or health check.
- **Last error**, when the last run failed.
- Links to the pages that already manage that connection: **Schedule sync**,
  **Import schedule**, **Instructor directory**, **Departments**, **LMS
  setup**, **Site check**, and the admin pages for LTI connections and alert
  history. The Connections page doesn't repeat what those pages do.

The single sign-on page also lists the addresses your identity team needs
(metadata and ACS for SAML, the redirect URI for OpenID Connect).

## Run now

| Connection | Button | When it's offered |
|---|---|---|
| Class schedule | **Sync now** | When the sync is quick: reading IT's database views (`SIS_ADAPTER=sql`), the saved copy of Banner's data (`BANNER_SSB_SNAPSHOT_DIR`), or CSV files in `SIS_CSV_DIR`. Reading straight from the SIS, or downloading a fresh Banner copy, can take many minutes, longer than a web page can wait; that stays with the nightly job, and the page says so. Not offered while another sync is running. |
| Instructor directory | **Refresh now** | When a source is set up (`INSTRUCTOR_DIRECTORY_SOURCE`). |
| Departments | **Refresh now** | When a department table is set up (`DEPARTMENT_SOURCE` is `csv`, `json` or `sql`, or `sis` with a schedule adapter that knows departments). Not offered when that means reading Banner's whole course catalog live (`banner_ssb` with no saved copy); that runs with the nightly sync. |
| Email | **Send me a test email** | When email is set up (`EMAIL_HOST`). It goes to your own account's address. |
| Scheduled jobs | **Check now** (`check_health`) | Always. Runs the hourly health check now and emails alerts if needed. |

**Sync now** works even while the automatic sync is paused. Each run is
recorded on the Schedule sync page with your name, and in the audit trail as
`connection.run`.

## Fallback: upload a CSV file

Use an upload when a connection can't be live yet (IT hasn't set up the view
or web address), to try a setup, or to fix something before the next sync.
Once the live connection runs, the next sync or refresh brings in the
official data again.

- **Class schedule**: upload `terms.csv` and `sections.csv`, the same files and
  columns as the [Import schedule page](sis-adapters.md#the-csv-files). You come
  back to the Connections page afterwards.
- **Instructor directory**: upload the directory as one CSV file, with the
  column names set on the same page. This works even when no live source is
  set up, so you can start with a file from IT staff while they set up the
  database view or web address. The file is checked first; if a column is missing or a row is wrong,
  nothing is saved and the page says which row to fix. Then it replaces the
  saved directory, exactly like a refresh, and instructors are matched again.
  Each upload is in the audit trail as `connection.upload` and
  `directory.refreshed`.
- **Departments**: upload the department table as one CSV file, with the
  columns set on the same page (subject and department required, course number
  and college optional). Like the official table, an upload only fills gaps:
  subjects and courses that already have a department stay where they are,
  and choices made on the [Departments page](departments.md) always win. A file
  with a missing column or a bad row changes nothing. Each upload is in the
  Departments page's **Recent reads** and in the audit trail as
  `connection.upload` and `departments.refreshed`.

## Change a setting

Each connection's page has a **Settings** form with what can safely be changed
there: column and attribute names, which terms to sync, on/off switches, who
gets alerts, the times Syllabrary expects jobs to run, and so on. The full list
is [below](#every-setting-you-can-change-here).

![The instructor directory's connection page: status (read from a database view), a fallback CSV upload, and settings](screenshots/guide/admin-connection-directory.jpg)

How it works:

- Every setting starts as a **server setting** (an environment variable in the
  `.env` file or your platform's settings; see the
  [settings reference](admin-reference.md#4-settings-reference)).
- When you change one here, the new value is **stored in the database** and
  **wins over the server setting**, without a restart. Only values that differ
  from the server setting are stored.
- A setting changed here says who changed it and when, and shows the server
  setting it replaced, with **Go back to the server setting**.
- Every change, and every return to the server setting, is in the **audit
  trail** (`connection.setting_changed`, `connection.setting_reset`) with the
  old and new value. The page lists recent changes at the bottom.
- Values are checked before they are saved: term codes, times, email
  addresses and domains, number ranges (Banner requests at least half a second
  apart), and so on. With single sign-on turned on, the allowed email domains can't be
  emptied here.

**On/off switches.** Three connections can be paused from the page:

- **Automatic schedule sync is on** (`SIS_SYNC_ENABLED`). Off: the scheduled
  `sync_sis` still runs but changes nothing (it still refreshes the instructor
  directory). The Site check shows the sync as paused rather than late.
  `sync_sis --force` and **Sync now** still sync.
- **Automatic directory refresh is on** (`INSTRUCTOR_DIRECTORY_ENABLED`). Off:
  no refresh after each sync. The people already read stay, and single sign-on
  keeps using them.
- **Health alert emails are on** (`HEALTH_ALERTS_ENABLED`). Off: the hourly
  check still runs and the Site check still shows problems, but nobody is
  emailed.

Each **LTI connection** on the LMS page can be turned on or off, and its
course mapping (the launch value with the section ID, the pattern, and where
the term comes from; see [LMS and LTI 1.3](lms-lti.md)) can be changed there.
Its keys, addresses and account-linking choice stay in the admin.

## Read-only settings

Each page also lists the related settings that can only be changed on the
server, with their current values. They stay there for one of these reasons:

- **Secrets** (passwords, keys, client secrets, database accounts, the
  directory's and department table's authorization headers) are kept in the server settings or your
  secret store. The page shows only **Set** or **Not set**, never the value,
  and they can never be stored in the database.
- **Addresses and folders** (the SIS adapter, schedule view queries, Banner address, CSV folder,
  directory and department table locations and queries, mail relay) decide what the server connects to or reads
  from, so only someone with access to the server changes them. Web addresses
  are shown without any user name, password or query string.
- **Sign-in safety** settings (`LOCAL_LOGIN`, `SSO_ALLOW_ANY_DOMAIN`,
  `SSO_LINK_SUPERUSERS`, `SSO_LINK_STAFF_BY_EMAIL`,
  `SSO_OIDC_REQUIRE_EMAIL_VERIFIED`, and `SSO_ATTR_UID`, which would re-key every
  linked account) could let people in who shouldn't be.
- **Start-up** settings (the sign-in protocol and the identity provider's
  details) are read when Syllabrary starts.
- **Records**: `AUDIT_RETENTION_DAYS` decides which audit events are deleted,
  so it follows your records retention schedule.

To change one, edit the server settings and restart Syllabrary (your install
guide's "change a setting" step).

## Scheduled jobs

Syllabrary can't see cron, systemd timers or Task Scheduler. The **Scheduled
jobs** page lists each job (`sync_sis`, `download_banner` when used,
`sync_directory`, `check_health`, `record_backup`, `verify_audit_log`,
`prune_audit_log`), what it does, when Syllabrary expects it, and when it last
reported in.

![The Scheduled jobs page](screenshots/guide/admin-connection-jobs.jpg)

The **Nightly sync time** setting (`SIS_SYNC_TIME`) only tells Syllabrary when
your scheduler runs the sync, so pages can say when the next one is due and
warn when one is late. To move the job itself, change the scheduled task. The
backup and certificate warnings (`BACKUP_MAX_AGE_HOURS`, `CERT_WARN_DAYS`) are
changed here too.

## The data map

**Open the data map** on the Connections page shows how data flows: each
outside system on the left, Syllabrary's records in the middle, and the mail
relay (where alerts go out) on the right. Each line is one system feeding one
record.

![The data map overview](screenshots/guide/admin-data-map.jpg)

- Select a **system** (a box on the left, or its name under the picture) to open
  its connection, or to show only its lines and fields.
- Select a **record** (a box in the middle, such as Section or Instructor) to
  see only the fields that feed it.

Below the picture, **Field by field** lists every association, one table per
system: the outside field (a CSV column, Banner field, directory column,
sign-in attribute or LMS launch value), how Syllabrary uses it, and the
Syllabrary field it ends up in. **Copied** means the value is stored;
**Matched** means it is used to find an existing record (for example, the
sign-in email finds the instructor with that email); **Decides** means it
changes what happens (for example, groups decide who is an administrator);
**Sent** means it goes out. **Change** opens the setting or page that controls
that row. Names you changed on the Connections page, such as the directory's
column names, show as they are now.

![The field tables, showing what feeds the Instructor record](screenshots/guide/admin-data-map-fields.jpg)

**Download the whole map as a CSV file** gives IT the same list for their
own records or a data inventory.

The picture is drawn on the server with no JavaScript, every box is a link you
can reach with the keyboard, and the tables are its full text version.

## Every setting you can change here

"Superusers" marks settings only a superuser can change.

| Connection | Setting | Environment variable |
|---|---|---|
| Class schedule | Automatic schedule sync is on | `SIS_SYNC_ENABLED` |
| Class schedule | Terms to sync | `SIS_SYNC_TERMS` |
| Class schedule | Fetch course descriptions / learning outcomes from Banner | `BANNER_SSB_DESCRIPTIONS`, `BANNER_SSB_OUTCOMES` |
| Class schedule | Seconds between Banner requests (0.5 or more) | `BANNER_SSB_DELAY` |
| Class schedule | Re-check descriptions after (days), per sync | `SIS_DESCRIPTION_REFRESH_DAYS`, `SIS_DESCRIPTION_REFRESH_PER_RUN` |
| Instructor directory | Automatic directory refresh is on | `INSTRUCTOR_DIRECTORY_ENABLED` |
| Instructor directory | Column names (ID, email and sign-in ID columns: superusers) | `INSTRUCTOR_DIRECTORY_COLUMN_*` |
| Instructor directory | Sign-in ID holds (superusers) | `INSTRUCTOR_DIRECTORY_SSO_VALUE` |
| Instructor directory | JSON list key | `INSTRUCTOR_DIRECTORY_JSON_KEY` |
| Instructor directory | Match by name; use the directory's email (superusers) | `INSTRUCTOR_DIRECTORY_MATCH_BY_NAME`, `INSTRUCTOR_DIRECTORY_UPDATE_EMAILS` |
| Departments | Column names for subject, course number, department and college | `DEPARTMENT_SOURCE_COLUMN_*` |
| Departments | JSON list key | `DEPARTMENT_SOURCE_JSON_KEY` |
| Single sign-on | Sign-in button text | `SSO_BUTTON_LABEL` |
| Single sign-on | Allowed email domains, allowed groups, administrator groups (superusers) | `SSO_ALLOWED_EMAIL_DOMAINS`, `SSO_ALLOWED_GROUPS`, `SSO_ADMIN_GROUPS` |
| Single sign-on | Create accounts for new people (superusers) | `SSO_AUTO_CREATE_USERS` |
| Single sign-on | Attribute names for email, names, employee ID and groups (superusers) | `SSO_ATTR_EMAIL`, `SSO_ATTR_FIRST_NAME`, `SSO_ATTR_LAST_NAME`, `SSO_ATTR_FULL_NAME`, `SSO_ATTR_EMPLOYEE_ID`, `SSO_ATTR_GROUPS` |
| LMS | Each LTI connection: on or off, course mapping | (stored on the LTI connection) |
| Email | Health alert emails are on | `HEALTH_ALERTS_ENABLED` |
| Email | Who gets health alerts; sender address; repeat every (hours) | `ALERT_EMAILS`, `DEFAULT_FROM_EMAIL`, `ALERT_REPEAT_HOURS` |
| Scheduled jobs | Nightly sync time | `SIS_SYNC_TIME` |
| Scheduled jobs | Backup and certificate warnings | `BACKUP_MAX_AGE_HOURS`, `CERT_WARN_DAYS` |

Settings changed here are rows in the database table
`syllabrary_connectionsetting` (one row per setting: name, value, who, when),
so they are kept in your database backups. To undo all of them at once, an
administrator with database access can empty that table; Syllabrary then uses
the server settings again.
