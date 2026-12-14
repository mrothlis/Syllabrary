# Instructor directory

The instructor directory is a table IT staff give Syllabrary. It has one row
per instructor with three things in it: the ID your student information system
(SIS) uses for them, their email address, and the ID single sign-on sends when
they sign in. Syllabrary reads it live, straight from IT's database view or
web address, after every nightly schedule sync, so it stays current with no
files to send. It uses the table to connect each person who signs in to their
own courses. A CSV file is the fallback, for when IT can't offer a direct
connection.

**Who this page is for:** the Syllabrary administrator, and the IT staff
who look after the SIS and single sign-on. Each step says who does it.

## Contents

- [Do you need it?](#do-you-need-it)
- [Step 1. Send the request to IT staff](#step-1-send-the-request-to-your-it-department)
- [Step 2. IT builds the table](#step-2-it-builds-the-table)
- [Step 3. Put the settings in Syllabrary](#step-3-put-the-settings-in-syllabrary)
- [Step 4. Test it](#step-4-test-it)
- [Step 5. Match the instructors left over](#step-5-match-the-instructors-left-over)
- [How matching works](#how-matching-works)
- [Every setting](#every-setting)
- [Troubleshooting](#troubleshooting)
- [For developers: other sources](#for-developers-other-sources)

## Do you need it?

Syllabrary gets instructors from the course schedule. Some schedules give a
real ID and an email for each instructor. Others don't. For example, Banner's
public class search shows instructor names, but shows emails for only some
instructors, and its instructor IDs change every time it is read, so they
aren't real IDs.

Without a directory, single sign-on finds an instructor's courses only if the
schedule has the same email address that single sign-on sends. With a
directory, Syllabrary can also find them through the ID single sign-on sends
or their SIS ID, even when the schedule has no email or a different one.

**Set it up if** you use [single sign-on](single-sign-on.md) and your
schedule doesn't have every instructor's institutional email. If your schedule
already has real SIS IDs and institutional emails for everyone (for example from a
[database view of the schedule](sis-adapters.md#read-only-database-views-sql)),
you can skip it.

It is optional. With no directory, everything else works as before.

## Step 1. Send the request to your IT department

*Who: the Syllabrary administrator.*

Copy this, replace `syllabus.example.edu` with your Syllabrary address, and
send it to IT staff the way they ask (ticket, form or email). It usually goes
to two teams: the people who run the SIS (Banner, Colleague, PeopleSoft and so
on), and the identity team who run single sign-on.

> **Subject: Instructor directory feed for Syllabrary (syllabus library)**
>
> Syllabrary, our syllabus library at https://syllabus.example.edu, needs a
> read-only list of instructors so that each instructor who signs in with
> their institutional account gets their own courses.
>
> **What we need:** one row per instructor (anyone who might teach a course;
> all faculty and staff is fine), with these columns:
>
> | Column | Required? | What it holds |
> |---|---|---|
> | `instructor_id` | Required | The person's ID in the SIS (in Banner, the Banner ID such as `900123456`, not the PIDM). |
> | `email` | Required unless `sso_id` is given | Their institutional email address. |
> | `sso_id` | Recommended | The value single sign-on sends to Syllabrary for this person. See below. |
> | `first_name`, `last_name` | Recommended | Their name, to help match people the schedule lists by name only. |
>
> No other personal data, please: no birth dates, no SSNs, nothing about
> students.
>
> **The sign-in ID (`sso_id`).** It must be exactly the value our sign-in
> service sends Syllabrary as the person's ID: for SAML, the NameID or the
> attribute we agreed on (often `eduPersonPrincipalName`, such as
> `jdoe@example.edu`); for OpenID Connect, the `sub` claim. If it's easier,
> release the SIS ID to Syllabrary as an attribute or claim instead, and the
> `sso_id` column can be left out.
>
> **How you can provide it** (in order of preference):
>
> 1. **A read-only database view** (preferred), named
>    `syllabrary_instructor_directory` if possible, and a database account
>    that can read only that view. Tell us the host, port, database or service
>    name, and send the password through a secure channel. Syllabrary reads it
>    directly, so it is always current.
> 2. **An https:// web address** that returns JSON (or CSV), with a key in
>    the Authorization header if you like.
> 3. **Only if neither is possible: a CSV file** with a header row, UTF-8,
>    replaced at least nightly, in a folder on the Syllabrary server or on a
>    file share it can read.
>
> **How often:** at least once a day, before 2 AM. Syllabrary reads it after
> its nightly schedule sync. Hourly is fine too.

Ask the identity team at the same time which attribute holds the sign-in ID
they will put in `sso_id`, so you can set
[`INSTRUCTOR_DIRECTORY_SSO_VALUE`](#every-setting) to match.

## Step 2. IT builds the table

*Who: IT staff.*

A database view is best, then a web address; a CSV file is the fallback. The
column names can be different from the ones
above; the administrator tells Syllabrary the real names in Step 3. Letter
case doesn't matter.

### A database view

Syllabrary runs one `SELECT` on the view each time and changes nothing. It
refuses any statement that isn't a single `SELECT`, and rolls back after
reading. Still, give it an account that can read only this view.

**Example for Banner (Oracle).** This is an example to adapt, not a tested
view for your institution. Check each table, column and code with your Banner
team, especially the email type code, which differs between institutions.

```sql
-- EXAMPLE ONLY. Adapt the email code ('CAMP') and the term ('202401') to your institution.
CREATE OR REPLACE VIEW syllabrary_instructor_directory AS
SELECT s.spriden_id         AS instructor_id,
       LOWER(e.goremal_email_address) AS email,
       LOWER(e.goremal_email_address) AS sso_id,   -- or the login name your sign-in service sends
       s.spriden_first_name AS first_name,
       s.spriden_last_name  AS last_name
  FROM spriden s
  LEFT JOIN goremal e
         ON e.goremal_pidm = s.spriden_pidm
        AND e.goremal_emal_code = 'CAMP'           -- your institutional email type
        AND e.goremal_status_ind = 'A'
 WHERE s.spriden_change_ind IS NULL                -- current ID and name only
   AND s.spriden_entity_ind = 'P'
   AND EXISTS (SELECT 1 FROM sirasgn a             -- taught or assigned to teach recently
                WHERE a.sirasgn_pidm = s.spriden_pidm
                  AND a.sirasgn_term_code >= '202401');

CREATE USER syllabrary_ro IDENTIFIED BY "a-long-random-password";
GRANT CREATE SESSION TO syllabrary_ro;
GRANT SELECT ON syllabrary_instructor_directory TO syllabrary_ro;
```

If a person can have more than one active email of that type, keep one (for
example add `AND e.goremal_preferred_ind = 'Y'`), because each instructor ID
may appear only once. If single sign-on sends a login name that lives outside
Banner (for example in Active Directory), IT may need to add it from there,
or release the Banner ID to Syllabrary at sign-in instead and leave `sso_id`
out.

Because the account reaches the view by its owner's schema, the query in Step
3 may need the schema name, such as `SELECT * FROM baninst1.syllabrary_instructor_directory`.

**Other systems** (Colleague on SQL Server, PeopleSoft, a data warehouse): any
view with the same columns works. For SQL Server:

```sql
CREATE VIEW dbo.syllabrary_instructor_directory AS
SELECT person_id AS instructor_id, campus_email AS email, login_name AS sso_id,
       first_name, last_name
  FROM your_people_table
 WHERE is_instructor = 1;
```

### A web address

Serve JSON like this over https (CSV in the layout shown under the fallback below also works):

```json
[
  {"instructor_id": "900123456", "email": "jdoe@example.edu", "sso_id": "jdoe@example.edu",
   "first_name": "Jordan", "last_name": "Doe"}
]
```

If the list is inside an object, such as `{"data": [ ... ]}`, tell the
administrator the key (`data`). Plain `http://` is refused, except to the same
computer, because the list has staff emails and IDs in it.

### Fallback: a CSV file

Only when a view or web address isn't possible.

```csv
instructor_id,email,sso_id,first_name,last_name
900123456,jdoe@example.edu,jdoe@example.edu,Jordan,Doe
900654321,rlee@example.edu,rlee@example.edu,Riley,Lee
```

Put it where Syllabrary can read it. On a server installed with the
[Linux server with Docker guide](install/linux-docker.md), make a folder
`data/directory` inside the Syllabrary folder (for example
`/opt/syllabrary/data/directory/instructors.csv`). The app sees that folder as
`/data/directory`. Without Docker it is the same host folder,
`/opt/syllabrary/data/directory`; on Windows, `C:\Syllabrary\data\directory`. Replace the whole file each time, ideally by writing a new
file and renaming it over the old one, so Syllabrary never reads half a file.

## Step 3. Put the settings in Syllabrary

*Who: the Syllabrary administrator, on the server.*

Open the settings file (on a Docker install: `sudo nano .env` in the
Syllabrary folder; other setups: see
[Changing a setting](install/set-up.md#running-a-command-on-your-setup)).
Add the lines for the way IT chose.

**A database view:**

```ini
INSTRUCTOR_DIRECTORY_SOURCE=sql
INSTRUCTOR_DIRECTORY_DATABASE_URL=oracle://syllabrary_ro:PASSWORD@db.example.edu:1521/PROD
INSTRUCTOR_DIRECTORY_QUERY=SELECT * FROM syllabrary_instructor_directory
```

**A web address:**

```ini
INSTRUCTOR_DIRECTORY_SOURCE=csv
INSTRUCTOR_DIRECTORY_LOCATION=https://data.example.edu/syllabrary/instructors.csv
INSTRUCTOR_DIRECTORY_AUTH_HEADER=Bearer the-key-IT-gave-you
```

(For JSON use `INSTRUCTOR_DIRECTORY_SOURCE=json`, and
`INSTRUCTOR_DIRECTORY_JSON_KEY=data` if the list is under a key.)

**Fallback, a CSV file on the server:**

```ini
INSTRUCTOR_DIRECTORY_SOURCE=csv
INSTRUCTOR_DIRECTORY_LOCATION=/data/directory/instructors.csv
```

For a database view, the address is written like `DATABASE_URL`. For Oracle the last part is the
service name. If the password has characters such as `@`, `:` or `/` in it,
write them as `%40`, `%3A` and `%2F`. Each kind of database needs its driver
installed once. PostgreSQL's is already there. For the others, use the line
for your setup (`oracle` for Banner; `sqlserver` or `mysql` otherwise):

| Setup | Install the Oracle driver |
|---|---|
| Linux with Docker | Add `DATABASE_DRIVERS=oracle` to `.env`, then `sudo ./syllabrary.sh restart` (it rebuilds the app with the driver). If `DATABASE_DRIVERS` is already set, add `oracle` after a space, inside quotes: `DATABASE_DRIVERS="sqlserver oracle"`. |
| Linux without Docker | `sudo /opt/syllabrary/venv/bin/pip install -r /opt/syllabrary/requirements-oracle.txt`, then restart the service |
| Windows Server | In an administrator PowerShell: `cd C:\Syllabrary` then `.\venv\Scripts\python.exe -m pip install -r requirements-oracle.txt`, then restart the site in IIS |
| Azure, AWS, Google Cloud | Build the image with `--build-arg DATABASE_DRIVERS=oracle` (each cloud guide shows where the build line is) |

For SQL Server or MySQL, use `requirements-sqlserver.txt` or
`requirements-mysql.txt` and `sqlserver` or `mysql` the same way. The Oracle
driver runs in "thin" mode, so no Oracle Client install is needed.

**If IT's column names differ** from `instructor_id`, `email`, `sso_id`,
`first_name` and `last_name`, say which is which. For example, for a view with
columns `SPRIDEN_ID`, `EMAIL_ADDRESS` and `USERNAME`:

```ini
INSTRUCTOR_DIRECTORY_COLUMN_ID=SPRIDEN_ID
INSTRUCTOR_DIRECTORY_COLUMN_EMAIL=EMAIL_ADDRESS
INSTRUCTOR_DIRECTORY_COLUMN_SSO_ID=USERNAME
```

**Say what the sign-in ID column holds,** so Syllabrary compares it with the
right thing from single sign-on:

| What IT put in `sso_id` | Setting |
|---|---|
| The ID single sign-on uses for the person (SAML NameID or the `SSO_ATTR_UID` attribute; OpenID Connect `sub`) | `INSTRUCTOR_DIRECTORY_SSO_VALUE=uid` (the default) |
| The email address single sign-on sends | `INSTRUCTOR_DIRECTORY_SSO_VALUE=email` |
| The employee or SIS ID single sign-on sends | `INSTRUCTOR_DIRECTORY_SSO_VALUE=employee_id` |
| Some other attribute or claim | its name, for example `INSTRUCTOR_DIRECTORY_SSO_VALUE=urn:oid:0.9.2342.19200300.100.1.1` |

Save the file and restart Syllabrary (Docker: `sudo ./syllabrary.sh restart`).

## Step 4. Test it

*Who: the Syllabrary administrator, on the server.*

Read the directory without saving anything:

```bash
python manage.py sync_directory --check
```

(Docker: `docker compose exec app python manage.py sync_directory --check`.)
It says how many people it read and shows the first row, or says exactly what
is wrong, such as a missing column. When it looks right, read it for real:

```bash
python manage.py sync_directory
```

You can also do both from the browser: on the
[Connections page](connections.md), open **Instructor directory** and use
**Refresh now**. As a fallback, that page can also **upload the directory as
a CSV file**, for a one-off fix or to try the setup before IT's connection
exists, and lets an administrator
adjust the column names and matching settings without a restart (column names
that decide sign-in matches need a superuser).

From now on it is read at the end of every `sync_sis` run, so nothing else
needs scheduling. (**Automatic directory refresh is on** on the Connections
page, or `INSTRUCTOR_DIRECTORY_ENABLED=false`, pauses that.) (`sync_sis --no-directory` skips it.) If the directory can't
be read, the schedule is still saved, the sync ends with an error, and
Syllabrary keeps using the directory as it was last read.

## Step 5. Match the instructors left over

*Who: the Syllabrary administrator, in the browser.*

Open **Schedule sync** (or **Import schedule**) and find the **Instructor
directory** box. It shows when the directory was last read, how many people
are in it, and how many instructors teaching this term or later are matched.
**Open the instructor directory page** for the details. There you can:

- **Refresh now**, to read the directory straight away.
- **Instructors to match**: instructors teaching this term or later who
  couldn't be matched safely, and why. Pick the right row, type the person's
  instructor ID from the directory, or choose **Not in the directory** (for
  example, a guest instructor). Your choice is kept; later refreshes don't
  change it.
- **Matched by name: please check**: instructors the schedule gave no ID or
  email for, matched because only one person in each list has that name.
  **Confirm** each, or choose **Wrong person**.
- **Recent refreshes**, with what each one read and changed.

Every refresh is in the audit trail as `directory.refreshed`, and every choice
on this page as `directory.matched_by_hand`, `directory.marked_not_listed` or
`directory.match_reset`. The rows themselves are in **Admin, Instructor
directory** (read-only: change them in IT's table).

## How matching works

At each refresh, every instructor in the schedule is matched to a directory row:

1. **By instructor ID**, when the schedule's instructor ID is the same as the
   directory's. Schedules from CSV files with real SIS IDs match this way.
2. **By email**, when the schedule has an email (Banner's class search uses
   the email as the ID when it shows one) and exactly one directory row has it.
3. **By name**, only when no ID or email is available, exactly one directory
   row has that first and last name, no other schedule instructor has it, and
   the emails don't disagree. Turn this off with
   `INSTRUCTOR_DIRECTORY_MATCH_BY_NAME=false`.

Anything less certain is left for you on the directory page. Matches made or
refused on that page are never changed by a refresh.

A matched instructor gets the directory's email address
(`INSTRUCTOR_DIRECTORY_UPDATE_EMAILS=false` turns this off). Names shown to
students still come from the schedule.

People who leave the directory are marked inactive, not deleted. If a read
has no rows, or is missing more than a fifth of the people (and more than 5),
nobody is marked as having left, and the refresh shows a warning. Run
`python manage.py sync_directory --allow-drop` once if that is really right.

**At sign-in** ([single sign-on](single-sign-on.md#how-people-are-matched-to-their-courses)),
Syllabrary looks for the directory row whose sign-in ID matches, then whose
instructor ID matches the employee ID single sign-on sends, then whose email
matches. A value that matches two rows is not used. The instructor matched to
that row gets the account.

## Every setting

| Variable | Default | Purpose |
|---|---|---|
| `INSTRUCTOR_DIRECTORY_SOURCE` | none (off) | `sql` (a database view, preferred), `json` or `csv` (a web address or, as a fallback, a file), or an installed add-on. `ethos` is planned, not usable yet. |
| `INSTRUCTOR_DIRECTORY_LOCATION` | none | `csv`/`json`: a file path on the server, or an `https://` address. |
| `INSTRUCTOR_DIRECTORY_AUTH_HEADER` | none | Sent as the `Authorization` header to an `https://` address, such as `Bearer abc123`. Keep it secret. |
| `INSTRUCTOR_DIRECTORY_JSON_KEY` | none | `json`: the key the list is under, such as `data` or `results.people`. |
| `INSTRUCTOR_DIRECTORY_DATABASE_URL` | none | `sql`: a read-only database account, written like `DATABASE_URL`. |
| `INSTRUCTOR_DIRECTORY_QUERY` | `SELECT * FROM syllabrary_instructor_directory` | `sql`: the one `SELECT` to run. |
| `INSTRUCTOR_DIRECTORY_COLUMN_ID` | `instructor_id` | The column with the SIS ID. |
| `INSTRUCTOR_DIRECTORY_COLUMN_EMAIL` | `email` | The column with the email address. |
| `INSTRUCTOR_DIRECTORY_COLUMN_SSO_ID` | `sso_id` | The column with the sign-in ID. |
| `INSTRUCTOR_DIRECTORY_COLUMN_FIRST_NAME` | `first_name` | The column with the first name. |
| `INSTRUCTOR_DIRECTORY_COLUMN_LAST_NAME` | `last_name` | The column with the last name. |
| `INSTRUCTOR_DIRECTORY_COLUMN_NAME` | `name` | Optional: a column with the whole name, if there are no first and last name columns. |
| `INSTRUCTOR_DIRECTORY_SSO_VALUE` | `uid` | Which single sign-on value the sign-in ID column holds: `uid`, `email`, `employee_id`, or an attribute or claim name. |
| `INSTRUCTOR_DIRECTORY_MATCH_BY_NAME` | `true` | Match by name when nothing better is available and the name is unique on both sides. |
| `INSTRUCTOR_DIRECTORY_UPDATE_EMAILS` | `true` | Give matched instructors the directory's email address. |

## Troubleshooting

**"has no instructor_id column"**: the column is named something else. The
message lists the columns it found; set `INSTRUCTOR_DIRECTORY_COLUMN_ID` (and
the others) to match.

**"is not UTF-8 text"**: ask IT to export the file as UTF-8 ("CSV UTF-8" in
Excel).

**"row 12: instructor ID 900123456 is also on row 7"**: each person may be in
the table once. Usually the view joins to more than one email; keep one.

**"answered 401" or "403"**: the address needs a key. Check
`INSTRUCTOR_DIRECTORY_AUTH_HEADER` with IT.

**"The database driver ... is not installed"**: install it for your setup as
in [Step 3](#step-3-put-the-settings-in-syllabrary).

**"The directory database refused the query"**: the message after it is the
database's own. Common ones are a wrong password, a firewall between the two
servers, or a view name that needs its schema in front.

**Someone signs in and sees no courses**: open the directory page. If they are
under **Instructors to match**, match them. If they are matched, check with
IT that their `sso_id` is exactly what single sign-on sends; the audit trail
event `auth.sso_account_created` with their email means sign-in didn't find
them and made a new account.

## For developers: other sources

A source is a class with a `read()` method that returns
`integrations.directory.base.DirectoryRow` objects. Register one from your own
package under the `syllabrary.directory_sources` entry-point group (for example
an LDAP or Workday source), then set `INSTRUCTOR_DIRECTORY_SOURCE` to its
name. `rows_from_records()` turns dictionaries into checked rows using the
column settings above.

An **Ellucian Ethos** source is planned. It would read Ethos Integration's
`persons` resource (credentials for the Banner ID, emails, and usernames) for
the people in `section-instructors`. It needs an Ethos application and key
from IT staff and testing against a real tenant, so until then use a
database view or a web address (or, as a fallback, a CSV file).
