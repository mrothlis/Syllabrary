# Departments

Syllabrary groups courses into departments, and departments into colleges or
schools. That grouping decides:

- which sections each **department chair** sees on the compliance dashboard;
- which syllabi **department and college editors** can start, edit and approve
  ([access.md](access.md));
- which **department and college shared text** appears on each syllabus
  ([templates.md](templates.md)).

A course belongs to the department that lists its **subject prefix** (for
example `ENGL`). A single course can belong somewhere else (for example a
cross-listed course, or one another department teaches). Administrators manage
all of this on the **Departments** page, and any change applies everywhere as
soon as it is saved.

**Who this page is for:** the Syllabrary administrator, and the IT
staff who look after the student information system (SIS). Each step says who
does it.

## Contents

- [Where departments come from](#where-departments-come-from)
- [The Departments page](#the-departments-page)
- [Recommended: a live official department table from IT staff](#recommended-a-live-official-department-table-from-your-it-department)
  - [Step 1. Send the request to IT staff](#step-1-send-the-request-to-your-it-department)
  - [Step 2. IT builds the table](#step-2-it-builds-the-table)
  - [Step 3. Put the settings in Syllabrary](#step-3-put-the-settings-in-syllabrary)
  - [Step 4. Test it](#step-4-test-it)
- [Fallback: uploading a CSV](#fallback-uploading-a-csv)
- [How the table and your changes fit together](#how-the-table-and-your-changes-fit-together)
- [Every setting](#every-setting)
- [Troubleshooting](#troubleshooting)
- [For developers](#for-developers)

## Where departments come from

Departments are best kept up to date automatically, by a live connection that
is read after every nightly schedule sync. You can use these together:

1. **An official department table from IT staff (recommended).** A read-only
   database view (best) or a web address, with one row per subject or per
   course, read directly every night. It is the most accurate source, because
   it comes straight from the SIS's own course records. See
   [Recommended: a live official department table](#recommended-a-live-official-department-table-from-your-it-department).
2. **The SIS course catalog (the default, nothing to set up).** If your
   schedule comes from Banner 9's public class search, Syllabrary reads the
   catalog search after every schedule sync. It names each course's department
   and college, and each subject goes to the department that owns most of its
   courses. This is how departments are filled in on a new Banner install,
   before IT's table is ready.
3. **By hand**, on the Departments page. As a fallback, when no live
   connection is possible or for a one-off fix, you can also upload a CSV
   there, or IT can drop a CSV file on the server each night.

Whichever source is used, it **only fills gaps**: a subject or course that
nobody has placed yet goes where the table says. Nothing an administrator
placed is ever moved back. Where the table disagrees with a choice made on the
page, the page lists the difference so you can decide.

Departments are optional. Without any, the compliance dashboard groups by
subject and only administrators can open it.

## The Departments page

*Who: the Syllabrary administrator, in the browser.* Open **Get started**,
then **Departments** (or go to `/manage/departments/`). The **Schedule sync**
page and **Site check** also link to it.

![The Departments page. A Department table box says the table was last read today, there are 6 active departments, 1 subject in the current schedule has no department and 1 choice differs from the official table, with Read the table now and Upload a CSV (fallback). Below: Subjects that need a department lists COMM (course 1110, 1 section, not in the official table) with a Choose menu and a Place button; Different from the official table lists PSYC 3500, in the Department of Psychology here but the Department of Mathematics in the table, with Use the official table; then the six departments with their college, subjects, single courses (ENGL 2111 moved from English to History, PSYC 3500 kept in Psychology), chairs and current sections.](screenshots/guide/admin-departments.jpg)

From top to bottom:

- **Department table**: when the official table (or the SIS catalog) was last
  read and whether it worked, how many subjects still need a department, and
  how many of your choices differ from the table. **Read the table now** reads
  it straight away; **Upload a CSV (fallback)** applies a file you upload, for when there is no live connection or for a one-off fix. When the
  source is the live Banner course catalog (`DEPARTMENT_SOURCE=sis` with
  `SIS_ADAPTER=banner_ssb` and no `BANNER_SSB_SNAPSHOT_DIR`), the button is
  not shown: that read takes several minutes, so it happens only after the
  schedule sync or when you run `sync_departments`.
- **Subjects that need a department**: subjects with sections this term or
  later that belong to no department. Until you place them, no chair sees
  those sections and they get no department or college shared text. Choose a
  department and **Place**. If the official table names one, it is already
  chosen.
- **Different from the official table**: subjects or courses someone placed
  differently from what the table says. Your choice stays. **Use the official
  table** moves it to the table's department.
- **Departments**: every active department with its college, subjects, single
  courses (+ a course from another subject that belongs here, − a course of
  this department's subjects that belongs elsewhere, = a course kept here
  although the table puts it elsewhere), chairs, and how many current sections
  it has. **Add a department** adds one, optionally with its subjects and
  college.
- **Retired departments**, **The official table's columns**, and **Recent
  reads** with what each read added.

Open a department to change it:

![The Department of History page: its subject HIST with a menu to move it to another department, an Add a subject box, Single courses with ENGL 2111 moved here by admin and a link to let it follow its subject again, a Move a single course here box, Name and college with the names the official table uses, and Merge or retire.](screenshots/guide/admin-department-edit.jpg)

| To do this | Do this on the department's page |
|---|---|
| Move a whole subject to another department | Under **Subjects**, choose the department next to it and **Move**. |
| Bring a subject here | **Add a subject**. It leaves the department it was in. |
| Move one course here | **Move a single course here**, for example `COMM 3300`. |
| Let a moved course follow its subject again | **Let it follow its subject again** next to it. |
| Rename the department, or change its college | **Name and college**, then **Save**. A new college can be typed in. |
| Tell the table which department this is | **Names in the official table**, one per line. Renaming keeps the old name here automatically, so new subjects the table lists under the old name still come here. |
| Combine two departments | **Merge ... into**. Its subjects, single courses, chairs, department editors and shared text move to the other department, and this one is retired. |
| Stop using a department | **Retire**, once it has no subjects or courses. It keeps its history; the table can't put new subjects in it. **Restore** brings it back. |

Chairs and department editors are still chosen on the department's admin page
(**Admin, Departments**), linked at the bottom.

Every change is in the audit trail: `department.added`, `department.changed`,
`department.subject_moved`, `department.course_moved`,
`department.course_reset`, `department.merged`, `department.retired`,
`department.restored`, and `departments.refreshed` for each read of the table
or upload.

**When a change shows up:** at once. The compliance dashboard, the sections a
chair sees, what a department editor can edit, and the Sharing page all read
the mapping when the page opens. Published syllabi whose department or college
shared text changes because of a move get a new version straight away (or, for
very many syllabi, when `republish_shared_text` runs; **Site check** says
when that is needed).

## Recommended: a live official department table from your IT department

The SIS course catalog is a good start, but it decides each subject by
counting courses, and a public class search can't show everything. For the
pilot or a go-live, ask IT staff for a live connection to the official table:
a read-only database view is best, then a web address. Syllabrary reads it
after every nightly schedule sync, so new subjects and courses are placed with
no one sending files.

### Step 1. Send the request to your IT department

*Who: the Syllabrary administrator.*

Copy this, replace `syllabus.example.edu` with your Syllabrary address, and
send it to IT staff the way they ask (ticket, form or email). It goes to the
team that runs the SIS (Banner, Colleague, PeopleSoft and so on).

> **Subject: Department mapping feed for Syllabrary (syllabus library)**
>
> Syllabrary, our syllabus library at https://syllabus.example.edu, groups
> courses by department and college, so chairs can follow syllabus posting and
> department policies appear on the right syllabi. We'd like it to use the
> SIS's own course records for that.
>
> **What we need:** one row per course in the current catalog (or, if easier,
> one row per subject prefix), with these columns:
>
> | Column | Required? | What it holds |
> |---|---|---|
> | `subject` | Required | The subject prefix, such as `ENGL`. |
> | `course_number` | Recommended | The course number, such as `1101`. Leave it out for one row per subject. |
> | `department` | Required | The department's name as the SIS has it (the description, not the code). |
> | `college` | Recommended | The college or school's name. |
>
> No personal data is involved: only course, department and college names.
>
> **How you can provide it** (in order of preference):
>
> 1. **A read-only database view** (preferred), named
>    `syllabrary_department_map` if possible, and a database account that can
>    read only that view. Tell us the host, port, database or service name,
>    and send the password through a secure channel. (If you already gave us
>    the schedule or instructor directory views, the same account can read
>    this one too.)
> 2. **An https:// web address** that returns JSON (or CSV), with a key in
>    the Authorization header if you like.
> 3. **Only if neither is possible: a CSV file** with a header row, UTF-8,
>    replaced at least nightly, in a folder on the Syllabrary server or on a
>    file share it can read.
>
> **How often:** at least once a day, before 2 AM. Syllabrary reads it after
> its nightly schedule sync.

### Step 2. IT builds the table

*Who: IT staff.*

The column names can be different; the administrator tells Syllabrary the real
names in Step 3. Letter case doesn't matter. A row with no department is
skipped. When the table has one row per course, each subject goes to the
department that owns most of its courses, and only courses owned by another
department become single-course exceptions.

**A database view.** Syllabrary runs one `SELECT` on the view each time and
changes nothing; it refuses any statement that isn't a single `SELECT`, and
rolls back after reading.

**Example for Banner (Oracle).** This is an example to adapt, not a tested view
for your institution. Check each table, column and status code with your Banner team.

```sql
-- EXAMPLE ONLY. One row per course, from each course's latest catalog record.
CREATE OR REPLACE VIEW syllabrary_department_map AS
SELECT c.scbcrse_subj_code AS subject,
       c.scbcrse_crse_numb AS course_number,
       d.stvdept_desc      AS department,
       l.stvcoll_desc      AS college
  FROM scbcrse c
  JOIN stvdept d      ON d.stvdept_code = c.scbcrse_dept_code
  LEFT JOIN stvcoll l ON l.stvcoll_code = c.scbcrse_coll_code
 WHERE c.scbcrse_eff_term = (SELECT MAX(x.scbcrse_eff_term)
                               FROM scbcrse x
                              WHERE x.scbcrse_subj_code = c.scbcrse_subj_code
                                AND x.scbcrse_crse_numb = c.scbcrse_crse_numb)
   AND c.scbcrse_csta_code = 'A';          -- active courses; your status codes may differ

GRANT SELECT ON syllabrary_department_map TO syllabrary_ro;
```

**Other systems** (Colleague on SQL Server, PeopleSoft, a data warehouse): any
view with the same columns works.

**A web address:** serve JSON such as
`[{"subject": "ENGL", "course_number": "1101", "department": "English", "college": "College of Letters"}]`,
over https (or CSV with the same columns as the fallback file below).

**Fallback, a CSV file** (only when a view or web address isn't possible):

```csv
subject,course_number,department,college
ENGL,1101,English,College of Letters
ENGL,3105,Communication,College of Letters
MATH,1111,Mathematics,College of Science
```

Put it where Syllabrary can read it, as for the instructor directory: on a
Docker install, `data/directory` inside the Syllabrary folder (the app sees it
as `/data/directory`); without Docker, `/opt/syllabrary/data/directory`; on
Windows, `C:\Syllabrary\data\directory`. Replace the whole file each time.

### Step 3. Put the settings in Syllabrary

*Who: the Syllabrary administrator, on the server.*

Open the settings file (on a Docker install: `sudo nano .env` in the
Syllabrary folder; other setups: see
[Changing a setting](install/set-up.md#running-a-command-on-your-setup)), and
add the lines for the way IT chose.

**A database view:**

```ini
DEPARTMENT_SOURCE=sql
DEPARTMENT_SOURCE_DATABASE_URL=oracle://syllabrary_ro:PASSWORD@db.example.edu:1521/PROD
DEPARTMENT_SOURCE_QUERY=SELECT * FROM syllabrary_department_map
```

The address is written like `DATABASE_URL`, and needs the same database driver
as the instructor directory (for Banner, `oracle`; see
[installing the driver](instructor-directory.md#step-3-put-the-settings-in-syllabrary)).
The query may need the schema name, such as
`SELECT * FROM baninst1.syllabrary_department_map`.

**A web address:**

```ini
DEPARTMENT_SOURCE=csv
DEPARTMENT_SOURCE_LOCATION=https://data.example.edu/syllabrary/departments.csv
DEPARTMENT_SOURCE_AUTH_HEADER=Bearer the-key-IT-gave-you
```

(For JSON use `DEPARTMENT_SOURCE=json`, and `DEPARTMENT_SOURCE_JSON_KEY=data` if
the list is under a key.)

**Fallback, a CSV file on the server:**

```ini
DEPARTMENT_SOURCE=csv
DEPARTMENT_SOURCE_LOCATION=/data/directory/departments.csv
```

**If IT's column names differ**, say which is which. For example, for a view
with `SUBJ_CODE`, `CRSE_NUMB`, `DEPT_DESC` and `COLL_DESC`:

```ini
DEPARTMENT_SOURCE_COLUMN_SUBJECT=SUBJ_CODE
DEPARTMENT_SOURCE_COLUMN_COURSE_NUMBER=CRSE_NUMB
DEPARTMENT_SOURCE_COLUMN_DEPARTMENT=DEPT_DESC
DEPARTMENT_SOURCE_COLUMN_COLLEGE=COLL_DESC
```

Save the file and restart Syllabrary (Docker: `sudo ./syllabrary.sh restart`).
The column names and the JSON key can also be changed on the
[Connections page](connections.md) (**Departments and colleges**), with no
restart; a change there wins over the server setting and is in the audit trail.

### Step 4. Test it

*Who: the Syllabrary administrator, on the server.*

See what it would change, without saving anything:

```bash
python manage.py sync_departments --dry-run
```

(Docker: `sudo ./syllabrary.sh manage sync_departments --dry-run`.) It lists
each subject and course it would add, or says exactly what is wrong, such as a
missing column. When it looks right:

```bash
python manage.py sync_departments
```

From now on it is read at the end of every `sync_sis` run, so nothing else
needs scheduling (`sync_sis --no-departments` skips it). If it can't be read,
the schedule is still saved, departments stay as they were, and the
Departments page and **Site check** say what went wrong.

Then open the **Departments** page and place anything under **Subjects that
need a department**.

## Fallback: uploading a CSV

When there is no live connection yet, or for a one-off fix, an administrator
can upload a CSV with the same
columns on the Departments page (**Upload a CSV (fallback)**), or on the
[Connections page](connections.md) for departments. Like the feed, it only
fills gaps; to move something that is already placed, use the page. Each
upload is in **Recent reads** and the audit trail.

## How the table and your changes fit together

At each read:

1. Each **subject** nobody has placed goes to the department the table names.
   That department is found by its **names in the official table**, then by
   its current name; if there is none, it is created (with its college). A
   retired department never gets new subjects; the subject waits under
   **Subjects that need a department**, with the table's suggestion.
2. Each **course** the table places in a different department from the rest
   of its subject becomes a single-course exception, unless one already exists.
3. Nothing already placed is moved, renamed, merged or retired, and chairs and
   editors are never changed. Where the table disagrees, the Departments page
   lists it under **Different from the official table**.

So the usual way of working is: let the table fill everything in, fix
anything that is wrong on the Departments page, and ask IT to correct the SIS
when the table itself is wrong.

## Every setting

| Variable | Default | Purpose |
|---|---|---|
| `DEPARTMENT_SOURCE` | `sis` | `sis` (the SIS course catalog, when the schedule adapter can read one, such as Banner's class search), `csv`, `json`, `sql`, an installed add-on, or `off` (by hand only). |
| `DEPARTMENT_SOURCE_LOCATION` | none | `csv`/`json`: a file path on the server, or an `https://` address. |
| `DEPARTMENT_SOURCE_AUTH_HEADER` | none | Sent as the `Authorization` header to an `https://` address. Keep it secret. |
| `DEPARTMENT_SOURCE_JSON_KEY` | none | `json`: the key the list is under, such as `data`. |
| `DEPARTMENT_SOURCE_DATABASE_URL` | none | `sql`: a read-only database account, written like `DATABASE_URL`. Secret. |
| `DEPARTMENT_SOURCE_QUERY` | `SELECT * FROM syllabrary_department_map` | `sql`: the one `SELECT` to run. |
| `DEPARTMENT_SOURCE_COLUMN_SUBJECT` | `subject` | The column with the subject prefix. |
| `DEPARTMENT_SOURCE_COLUMN_COURSE_NUMBER` | `course_number` | The column with the course number (optional). |
| `DEPARTMENT_SOURCE_COLUMN_DEPARTMENT` | `department` | The column with the department name. |
| `DEPARTMENT_SOURCE_COLUMN_COLLEGE` | `college` | The column with the college or school name (optional). |

## Troubleshooting

**"has no department column"**: the column is named something else. The
message lists the columns it found; set the `DEPARTMENT_SOURCE_COLUMN_*`
settings to match.

**"row 12: ENGL 1101 is also on row 7"**: each subject, and each course, may
be in the table once.

**A new department appeared with the old name after a rename**: add the
table's name for it under **Names in the official table** on the department's
page, then merge the new one into it.

**"The SIS adapter in use can't say which department owns a subject"**: your
schedule comes from CSV files or another adapter without a catalog. Ask IT for
the table, upload a CSV, or place subjects by hand.

The source errors (files, addresses, database drivers and queries) are the same
as for the instructor directory; see its
[troubleshooting](instructor-directory.md#troubleshooting).

## For developers

Sources live in `integrations/departments/`: a source is a class with a
`read()` method that returns `MappingRow` objects, registered under the
`syllabrary.department_sources` entry-point group. `base.FIELDS` and
`base.field_map()` describe the columns and the fields they fill.
`syllabrary/departments.py` holds the rules: `DepartmentMap` answers "which
department is this course in" for every part of the app, `refresh()` and
`upload()` fill the gaps, and the administrator changes record their own audit
events. `status()` gives the summary the Schedule sync page shows.
