# SIS adapters

Syllabrary never edits your student information system. An SIS adapter reads
terms and sections, and `python manage.py sync_sis` saves them. **Set it up as
a live, automatic connection**: the nightly job (set up by `syllabrary.sh schedule-jobs`, a
Kubernetes CronJob, or Windows Task Scheduler) runs
`sync_sis`, which reads the SIS directly, so the schedule stays current with
no files to export or upload. CSV files are the fallback, for when no direct
connection is possible or for a one-off fix.

## Built in

| `SIS_ADAPTER` | Status | Use it when |
|---|---|---|
| `sql` | Working, **recommended** | IT staff can create two read-only views of the schedule in the SIS's database (or a reporting copy or data warehouse). Works with any SIS whose data IT can query: Ellucian Banner or Colleague, PeopleSoft Campus Solutions, Jenzabar, Anthology Student and others. See [Read-only database views](#read-only-database-views-sql). |
| `banner_ssb` | Working | You run Banner 9 and its public class search is open. Needs no database account; reads public schedule data only. **Get approval from whoever runs that Banner first.** See [Banner 9 class search](#banner-9-class-search-banner_ssb). |
| `csv` | Working, **fallback** | No direct connection is possible (for example a hosted SIS such as Workday Student with no database access), or you are trying Syllabrary before IT's connection is ready. Your SIS exports two CSV files: ideally a scheduled export that IT drops in a folder every night, which `sync_sis` reads by itself; or files an administrator uploads by hand. See [Fallback: CSV files](#fallback-csv-files-csv). |
| `ethos` | **Planned, not usable yet** | Will read Ellucian Banner or Colleague through Ethos Integration. Choosing it today stops with a message saying so. Use `sql` or `banner_ssb` instead. |

**Which to choose:**

1. **Your SIS keeps its data in a database IT can query** (nearly every
   on-premises SIS): ask IT for the two views and use `sql`.
2. **Banner 9, and the views aren't ready yet:** `banner_ssb` works without
   any account from IT, and you can move to `sql` later.
3. **Neither is possible:** ask for a nightly export to a folder on the server
   (`csv` with `SIS_CSV_DIR`); it still runs by itself every night. If your
   SIS has an API, you can also [write your own adapter](#writing-your-own-adapter).
4. **Manual upload** on the **Import schedule** page (**Schedule sync**, then
   **Manual upload**, once a sync runs) is for a pilot before any connection
   exists, or to correct something before the next sync.

Whichever you use, the **Schedule sync** page shows how each run went
([admin reference](admin-reference.md#schedule-sync-page)), and the
[Connections page](connections.md) shows its status and settings.

## Read-only database views (`sql`)

IT staff create two views (or saved queries) in the SIS database, with the
same columns as the [schedule columns](#the-schedule-columns) below, and a
database account that can read only those two views. Every sync reads them
afresh. Syllabrary runs one `SELECT` on each and changes nothing: it refuses
any statement that isn't a single `SELECT`, and rolls back after reading.

### Step 1. Send the request to your IT department

*Who: the Syllabrary administrator.* Copy this, replace
`syllabus.example.edu` with your Syllabrary address, and send it to the team
that runs the SIS the way they ask (ticket, form or email).

> **Subject: Read-only class schedule views for Syllabrary (syllabus library)**
>
> Syllabrary, our syllabus library at https://syllabus.example.edu, reads the
> class schedule every night so that each section has a syllabus page and
> each instructor sees their own courses. It never writes to the SIS.
>
> **What we need:** two read-only views in the SIS database (or a reporting
> copy), and a database account that can read only those two views:
>
> - `syllabrary_terms`: one row per term we should have (current and
>   upcoming), with the columns `code`, `name`, `start_date` and `end_date`.
> - `syllabrary_sections`: one row per active class section in those terms,
>   with the columns in the attached list (the tables under "The schedule
>   columns" in Syllabrary's SIS guide). Only `term_code`, `crn`, `subject`,
>   `course_number`, `section_number` and `title` are required.
>
> Course schedule data only: no student records, no SSNs, no birth dates.
> Tell us the host, port, and database or service name, and send the password
> through a secure channel. (If you also set up the instructor directory or
> department views for us, the same account can read all of them.)
>
> **How often:** Syllabrary reads the views every night, so they should
> always show the current schedule; there is nothing to export or send.

### Step 2. IT builds the views

*Who: IT staff.*

The column names must match the [schedule columns](#the-schedule-columns)
(letter case doesn't matter, so Oracle's capitals are fine). Dates can be real
date columns. Several instructors go in one value separated by `;`, in the
same order in `instructor_ids`, `instructor_names` and `instructor_emails`.

**Example for Banner (Oracle).** This is an example to adapt, not a tested
view for your institution. Check each table, column and status code with your
Banner team.

```sql
-- EXAMPLE ONLY. Adapt the term filter and status codes to your institution.
CREATE OR REPLACE VIEW syllabrary_terms AS
SELECT stvterm_code       AS code,
       stvterm_desc       AS name,
       stvterm_start_date AS start_date,
       stvterm_end_date   AS end_date
  FROM stvterm
 WHERE stvterm_end_date >= ADD_MONTHS(SYSDATE, -6)       -- recent and upcoming terms
   AND stvterm_code <> '999999';

CREATE OR REPLACE VIEW syllabrary_sections AS
SELECT s.ssbsect_term_code       AS term_code,
       s.ssbsect_crn             AS crn,
       s.ssbsect_subj_code       AS subject,
       s.ssbsect_crse_numb       AS course_number,
       s.ssbsect_seq_numb        AS section_number,
       NVL(s.ssbsect_crse_title, c.scbcrse_title) AS title,
       c.scbcrse_title           AS course_title,
       NVL(s.ssbsect_credit_hrs, c.scbcrse_credit_hr_low) AS credits,
       s.ssbsect_insm_code       AS modality,
       s.ssbsect_camp_code       AS campus,
       s.ssbsect_ptrm_start_date AS start_date,
       s.ssbsect_ptrm_end_date   AS end_date,
       (SELECT LISTAGG(p.spriden_id, ';')
               WITHIN GROUP (ORDER BY a.sirasgn_primary_ind DESC NULLS LAST, p.spriden_id)
          FROM sirasgn a
          JOIN spriden p ON p.spriden_pidm = a.sirasgn_pidm AND p.spriden_change_ind IS NULL
         WHERE a.sirasgn_term_code = s.ssbsect_term_code
           AND a.sirasgn_crn = s.ssbsect_crn) AS instructor_ids,
       (SELECT LISTAGG(p.spriden_first_name || ' ' || p.spriden_last_name, ';')
               WITHIN GROUP (ORDER BY a.sirasgn_primary_ind DESC NULLS LAST, p.spriden_id)
          FROM sirasgn a
          JOIN spriden p ON p.spriden_pidm = a.sirasgn_pidm AND p.spriden_change_ind IS NULL
         WHERE a.sirasgn_term_code = s.ssbsect_term_code
           AND a.sirasgn_crn = s.ssbsect_crn) AS instructor_names
  FROM ssbsect s
  JOIN scbcrse c
    ON c.scbcrse_subj_code = s.ssbsect_subj_code
   AND c.scbcrse_crse_numb = s.ssbsect_crse_numb
   AND c.scbcrse_eff_term = (SELECT MAX(x.scbcrse_eff_term) FROM scbcrse x
                              WHERE x.scbcrse_subj_code = s.ssbsect_subj_code
                                AND x.scbcrse_crse_numb = s.ssbsect_crse_numb
                                AND x.scbcrse_eff_term <= s.ssbsect_term_code)
 WHERE s.ssbsect_ssts_code = 'A'                          -- active sections; your codes may differ
   AND s.ssbsect_term_code IN (SELECT code FROM syllabrary_terms);

CREATE USER syllabrary_ro IDENTIFIED BY "a-long-random-password";
GRANT CREATE SESSION TO syllabrary_ro;
GRANT SELECT ON syllabrary_terms TO syllabrary_ro;
GRANT SELECT ON syllabrary_sections TO syllabrary_ro;
```

Meeting times, rooms, descriptions and learning outcomes are optional and can
be added later (for example from `SSRMEET`, `SCBDESC` and `SCASYLB`).
Instructor emails can come from the
[instructor directory](instructor-directory.md) instead.

**Other systems** (Colleague on SQL Server, PeopleSoft, Jenzabar, a data
warehouse): any two views with the same columns work. The
[table below](#where-to-find-each-value-in-your-sis) lists where each value
usually lives.

### Step 3. Put the settings in Syllabrary

*Who: the Syllabrary administrator, on the server.* Open the settings file
(on a Docker install: `sudo nano .env` in the Syllabrary folder; other setups:
see [Changing a setting](install/set-up.md#running-a-command-on-your-setup)):

```ini
SIS_ADAPTER=sql
SIS_DATABASE_URL=oracle://syllabrary_ro:PASSWORD@db.example.edu:1521/PROD
# Only if the views have other names or need their schema in front:
# SIS_TERMS_QUERY=SELECT * FROM baninst1.syllabrary_terms
# SIS_SECTIONS_QUERY=SELECT * FROM baninst1.syllabrary_sections
```

The address is written like `DATABASE_URL`; for Oracle the last part is the
service name, and characters such as `@`, `:` or `/` in the password are
written `%40`, `%3A` and `%2F`. Install the database driver once for your
setup (`oracle` for Banner; `sqlserver` or `mysql` otherwise), exactly as for
the [instructor directory](instructor-directory.md#step-3-put-the-settings-in-syllabrary).
Save the file and restart Syllabrary (Docker: `sudo ./syllabrary.sh restart`).

### Step 4. Test it and schedule it

*Who: the Syllabrary administrator, on the server.*

```bash
python manage.py sync_sis --list-terms    # reads the terms view, saves nothing
python manage.py sync_sis                 # reads both views and saves them
```

(Docker: `sudo ./syllabrary.sh sync --list-terms`, then `sudo ./syllabrary.sh sync`.) A missing
column, a refused password or a firewall in the way is reported in plain
words. When it works, schedule it nightly (`sudo ./syllabrary.sh schedule-jobs` on Docker,
answering yes to the nightly schedule sync; see your [install guide](INSTALL.md) for the
others). **Sync now** on the [Connections page](connections.md) also works
with views, because reading them is quick.

| Setting | Default | Meaning |
|---|---|---|
| `SIS_DATABASE_URL` | (none) | A read-only database account, written like `DATABASE_URL`. Secret. |
| `SIS_TERMS_QUERY` | `SELECT * FROM syllabrary_terms` | The one `SELECT` that lists terms. |
| `SIS_SECTIONS_QUERY` | `SELECT * FROM syllabrary_sections` | The one `SELECT` that lists sections. |

<a id="the-csv-files"></a>
## The schedule columns

The views and the fallback CSV files use the same columns: **terms** (one row
per term; the `syllabrary_terms` view or `terms.csv`) and **sections** (one row
per class section; the `syllabrary_sections` view or `sections.csv`).

Rules that apply to every view and file:

- **Dates** are date columns in a view. In a file they are written
  year-month-day with hyphens: **YYYY-MM-DD**, for example `2027-01-11` for
  11 January 2027. Spreadsheet programs often change
  dates to another format when they save, so if the import reports a date
  problem, open the file in a text editor and check.
- **Term codes can be any text** your SIS uses: `2027SP`, `2027-FA`, `FA27`
  or `202702`. (Banner uses six digits, year and month, like `202702`.)
  Syllabrary puts terms in order by their start date, so the code's format
  doesn't matter. Term codes and section IDs may only contain letters,
  digits, hyphens (`-`), underscores (`_`) and full stops (`.`), because they
  appear in web addresses. The sync tells you the row of any that don't.
- **Section IDs must be unique within a term.** The `crn` column holds the
  ID students and staff use for one class section. Banner calls it a CRN;
  other systems call it a class number, section ID, synonym or reference ID.
  The same ID can appear again in a different term. Set what students see it
  called in **Admin → Site settings → Name for a section ID**.
- **Instructor IDs must be stable and unique per person.** Use the SIS's
  person or employee ID, not a name or email if you can avoid it: Syllabrary
  uses the ID to recognize the same person from term to term. If a row has a
  name or email but no ID, the import keeps the instructor, uses their email
  (or, without one, their name) as the ID, and logs a warning.
- **Several instructors** go in one cell, separated by `;`, in the same order
  in `instructor_ids`, `instructor_names` and `instructor_emails`.
- **Optional columns** can be left out entirely, or left blank.
- Use course schedule data only. Never export student records.

### Terms columns (`syllabrary_terms` or terms.csv)

| Column | Required? | Longest | Example | What it holds |
|---|---|---|---|---|
| `code` | Yes | 20 characters | `2027SP` | The term code from your SIS. Letters, digits, `-`, `_` and `.` only. |
| `name` | Yes | 100 characters | `Spring 2027` | The term's name as students see it. |
| `start_date` | No | | `2027-01-11` | First day of the term, YYYY-MM-DD. Used to put terms in order, newest first. |
| `end_date` | No | | `2027-05-07` | Last day of the term, YYYY-MM-DD. |

### Sections columns (`syllabrary_sections` or sections.csv)

| Column | Required? | Longest | Example | What it holds |
|---|---|---|---|---|
| `term_code` | Yes | 20 characters | `2027SP` | The term this section is in. Must match a `code` in the terms view or terms.csv. |
| `crn` | Yes | 20 characters | `40123` | The section ID. Unique within a term. Letters, digits, `-`, `_` and `.` only. |
| `subject` | Yes | 10 characters | `HIST` | The subject prefix. |
| `course_number` | Yes | 10 characters | `1110` | The catalog number. |
| `section_number` | Yes | 10 characters | `01` | The section number students see. |
| `title` | Yes | 200 characters | `World History to 1500` | The section's title. For a topics course, the topic. |
| `course_title` | No | 200 characters | `Topics in Literature` | The course's catalog title, when sections have their own titles (topics courses). Leave blank to use `title`. |
| `description` | No | | `A survey of world civilizations to 1500.` | The catalog description. |
| `learning_outcomes` | No | | `Describe major civilizations \| Analyze primary sources` | The course's official learning outcomes, separated by a vertical bar (`\|`) or one per line inside the cell. |
| `meeting_times` | No | 300 characters | `MWF 9:00-9:50` | Days and times, written as you want students to see them. |
| `modality` | No | 100 characters | `In person` | How the class meets: in person, online, hybrid and so on. |
| `instructor_ids` | No | 100 characters each | `P1001` | Each instructor's SIS person ID, separated by `;`. |
| `instructor_names` | No | 200 characters each | `Riley Example` | Instructor names, in the same order. |
| `instructor_emails` | No | 254 characters each | `riley.example@example.edu` | Instructor emails, in the same order. Never shown publicly; used to match logins. |
| `credits` | No | 20 characters | `3` | Credit hours, for example `3` or `1-4`. |
| `location` | No | 200 characters | `Example Hall 104` | Building and room. |
| `campus` | No | 100 characters | `Main Campus` | Campus or site. |
| `start_date` | No | | `2027-01-11` | First class day, if it differs from the term's. YYYY-MM-DD. |
| `end_date` | No | | `2027-03-05` | Last class day. YYYY-MM-DD. |
| `crosslist_group` | No | 50 characters | `XL-HIST-ARTH` | Any value shared by sections, in the same term, that are one class listed under several courses. See [Cross-listed courses](#cross-listed-courses). |

These tables come from `integrations/sis/columns.py`, which the import page,
the templates, the view adapter and the CSV adapter also use; a test checks this page stays in
step.

### Where to find each value in your SIS

Every SIS names things differently, and institutions customize them. The table
below gives the usual names to look for in your reporting tool; **your SIS
may call them something else**, so check with whoever runs reports there.
Nothing here has been tested against a live copy of these systems.

| Column | PeopleSoft Campus Solutions | Workday Student | Ellucian Colleague | Jenzabar | Anthology Student |
|---|---|---|---|---|---|
| `term_code` | Term (`STRM`, for example 2272) | Academic Period (its reference ID) | Term (for example 2027SP) | Year and term codes (for example 2027 and SP), joined | Term code |
| `crn` | Class Number (`CLASS_NBR`) | Course Section reference ID | Section synonym | Course code with section, or section ID | Class section ID |
| `subject` | Subject (`SUBJECT`) | Course Subject | Section subject | Subject or department code | Course code prefix |
| `course_number` | Catalog Nbr (`CATALOG_NBR`) | Course Number | Course number | Course number | Course code number |
| `section_number` | Section (`CLASS_SECTION`) | Section Number | Section number | Section | Section |
| `title` | Class description (`DESCR`) | Course Section Title | Section short title | Course title | Course name |
| `instructor_ids` | Instructor EMPLID | Instructor's worker or employee ID | Faculty ID | Instructor ID | Instructor (staff) ID |
| `modality` | Instruction Mode | Delivery Mode | Instructional method | Delivery or instruction method | Delivery method |
| `crosslist_group` | Combined Section ID | Shared course listings of one section | Cross-list (`SEC.XLIST`) | Cross-listed course group | Cross-listed or shared class |

### Quarters, sessions and part-of-term

Syllabrary has no fixed idea of semesters. Each row of terms.csv is a term,
whatever your calendar calls it:

- **Quarters or trimesters:** one row per quarter, with its dates.
- **Sessions inside a term** (first and second eight weeks, summer sessions):
  either keep them in the parent term and give each section its own
  `start_date` and `end_date`, which syllabus pages show, or, if your SIS
  treats each session as its own term, give each session its own term code.
- **Term codes** are only identifiers. `start_date` puts terms in order, so
  always fill it in.

### Cross-listed courses

A cross-listed class is one class listed under more than one course number,
for example `HIST 3300` and `ARTH 3300`. Give its sections the same
`crosslist_group` value (any text, unique within the term). One syllabus can
then cover all of them: the instructor ticks every listing on **My syllabi**,
and the public page shows every course code. Sections of different courses
without a shared group can't share a syllabus.

### Topics courses

When sections of one course have their own titles (a "Special Topics" course
with a different topic each section), put the topic in `title` and the
catalog title in `course_title`. The course keeps its catalog title, and
each syllabus page shows the section's own title under it. Without
`course_title`, a section title only becomes the course title when every
section of that course has the same one.

## Fallback: CSV files (`csv`)

Use files when no direct connection is possible, or while IT sets one up.
Both ways below use the [schedule columns](#the-schedule-columns) above, as
two files with a header row, **terms.csv** and **sections.csv**, saved as
"CSV UTF-8".

- **A scheduled export (still automatic).** The SIS or a reporting job writes
  the two files to a folder on the Syllabrary server every night, and the
  nightly `sync_sis` reads them. Set `SIS_ADAPTER=csv` and `SIS_CSV_DIR`.
- **A manual upload (a one-off).** An administrator uploads the two files on
  the **Import schedule** page (Administration menu; **Schedule sync**, then
  **Manual upload**, once a sync runs) or on the
  [Connections page](connections.md). Good for a pilot before any connection
  exists, or to correct something before the next sync. With a live
  connection, the next sync replaces what you uploaded for the terms it
  covers, so fix the data in the SIS too.

The upload page has a download link for a template of each file, with two
made-up example rows; replace those rows with your own.
[`sample_data/`](../sample_data) holds a larger, fictional example that the
demo (`setup_demo`) uses.

### Export recipes (for a scheduled export)

These are outlines, not exact steps: the menus depend on your version and on
what your institution has turned on. Ask your registrar or SIS reporting team for
"a daily export of the class schedule with these columns", and show them
the tables above.

- **PeopleSoft Campus Solutions.** Build a PS Query (Query Manager) on the
  class tables (class, instructor and meeting pattern records) with the
  columns above, then schedule it through Process Scheduler to write a CSV
  file each night.
- **Workday Student.** Create a custom report on Course Sections for an
  Academic Period, with the columns above, then have it delivered as CSV on
  a schedule (for example through an outbound integration).
- **Ellucian Colleague.** Use your reporting tool (Colleague Studio, Query
  Builder or a saved query) to list sections for a term with the fields
  above, saved as CSV.
- **Jenzabar.** Run a SQL query or saved report against the section and
  instructor tables for the term, saved as CSV by a scheduled job.
- **Anthology Student.** Use a saved report or query on class sections for
  the term, exported as CSV.
- **Anything else.** Any report that can produce the columns works, even a
  spreadsheet maintained by hand and saved as CSV.

Meeting times, instructors and dates often live in separate tables. Join them
so each section is one row; put several instructors in one cell with `;`.

### Where the scheduled files go

Point `SIS_CSV_DIR` at the folder that holds the files (it has no default).
Files separated by semicolons instead of commas, as some spreadsheet
programs save them, also work.

## Which terms a sync changes

- **Database views and CSV files:** only the terms listed in the terms view
  or `terms.csv`. Other terms already in Syllabrary are left alone, so the
  view or export can hold just the current and upcoming terms.
- **Banner and other live systems:** every term the SIS offers that has not
  ended (by its end date in **Admin, Terms**; terms with no end date count as
  not ended). Archived terms are left alone.
- `--term CODE` (repeatable) or the `SIS_SYNC_TERMS` setting (codes
  separated by commas) names the terms instead. An administrator can also set
  the terms on the [Connections page](connections.md) (**Class schedule**),
  and pause the scheduled sync there (`SIS_SYNC_ENABLED`).

Within a synced term, a section the SIS no longer lists is marked "no longer
listed". As a guard against a cut-short export, a sync that would mark more
than a fifth of a term's listed sections (and more than five), or every one of
them, marks none and prints a warning. Run `sync_sis --allow-drop` (or tick
the box on the upload page) when the SIS really dropped them.

A file mistake (a missing column, a date that isn't YYYY-MM-DD, a section ID
twice in one term, a value longer than the database allows) stops the sync with a
message naming the file, row and column. Nothing is saved for a sync from views or
files with a mistake in them.

## Banner 9 class search (`banner_ssb`)

Reads the same public "Browse Classes" page a visitor sees in Banner 9
Self-Service (StudentRegistrationSsb): terms, CRNs, titles, credit hours,
meeting days and times, building and room, campus, part-of-term dates,
instructional method and instructor names and emails. It never signs in and
never reads student data.

These are not documented Ellucian API endpoints, so:

- **Ask first.** Get written approval from whoever runs the Banner (IT staff,
  or the system office if Banner is hosted for you) before turning it on.
  Ask whether they would rather give you
  [read-only views](#read-only-database-views-sql) instead.
- **Be gentle.** The adapter makes one request at a time and waits
  `BANNER_SSB_DELAY` seconds between requests. Run `sync_sis` no more than a
  few times a day, outside registration rush.
- Sync only the terms you need: `python manage.py sync_sis --term 202702`.
  Without `--term` it syncs every term Banner lists that has not ended.
  Banner doesn't give end dates, so enter them in **Admin, Terms**, or set
  `SIS_SYNC_TERMS`.
- Catalog descriptions cost one extra request per course. With
  `BANNER_SSB_DESCRIPTIONS=true` the first sync fetches them all (about 20
  minutes for 1,000 courses at the default pace). After that, each sync only
  fetches descriptions for new courses plus a few older ones
  (`SIS_DESCRIPTION_REFRESH_PER_RUN`, default 50, for courses not checked in
  `SIS_DESCRIPTION_REFRESH_DAYS`, default 30). A nightly sync stays around a
  minute or two. Descriptions edited in the admin are never overwritten with a
  blank, and section notes Banner adds below the description are left out.
- Course learning outcomes work the same way with `BANNER_SSB_OUTCOMES=true`:
  one extra request per course to the class search's **Syllabus** tab, which
  shows the "Learning Objectives" kept in Banner form SCASYLB. Courses with
  none filled in are left blank. They're tracked separately from
  descriptions, so turning this on later fetches every course's outcomes on
  the next sync. See [templates.md](templates.md#learning-outcomes).
- Instructors are identified by email when Banner shows one, otherwise by
  name. (The `bannerId` in the public search is made up per session, not the
  person's real Banner ID.)
- Banner's public search often hides instructor emails. Have IT staff
  provide the [instructor directory](instructor-directory.md), which is read
  after every sync and also matches single sign-on, or add them once with
  `import_instructor_emails` (see [instructor-emails.md](instructor-emails.md)).
- After each sync, the public course catalog search (a handful of requests)
  is read to learn each subject's department and college, and any subject
  without a department is placed (`DEPARTMENT_SOURCE=sis`, the default; run
  it by hand with `python manage.py sync_departments`). It never moves what
  an administrator placed. See [departments.md](departments.md).
- **Save a copy first (recommended).** With `BANNER_SSB_SNAPSHOT_DIR` set,
  each `sync_sis` saves Banner's answers in that folder, one term at a time,
  and imports from the saved files. A download that stops is picked up where
  it stopped on the next run; until a term finishes, the last complete copy
  is used, so a dropped connection never empties a term or loses 40 minutes
  of work. Descriptions and outcomes are kept from the last download while
  fresh (the same `SIS_DESCRIPTION_REFRESH_*` rules). `download_banner`
  saves without importing, and `sync_sis --no-download` imports without
  asking Banner. Without the setting, `sync_sis` reads Banner directly.
- Dropped connections, timeouts and server errors are tried again
  (`BANNER_SSB_RETRIES`, default 4, waiting 5, 15, 30 then 60 seconds).
- Banner can change these pages in an upgrade. If a sync fails, check the
  output of `python manage.py sync_sis`. The schedule stays as the last good
  sync left it; upload CSV files as a stopgap if something must change first.

| Setting | Default | Meaning |
|---|---|---|
| `BANNER_SSB_URL` | (none) | Base URL ending in `/StudentRegistrationSsb` |
| `BANNER_SSB_DELAY` | `1.0` | Seconds between requests |
| `BANNER_SSB_DESCRIPTIONS` | `false` | Also fetch catalog descriptions, one request per course |
| `BANNER_SSB_OUTCOMES` | `false` | Also fetch course learning outcomes (Syllabus tab), one request per course |
| `BANNER_SSB_SNAPSHOT_DIR` | (none) | Folder for saved copies of Banner's data; the sync imports from it |
| `BANNER_SSB_RETRIES` | `4` | Tries again after a dropped connection, timeout or server error |

## Ethos (Banner, Colleague): planned, not usable yet

The Ethos adapter is a placeholder. Setting `SIS_ADAPTER=ethos` stops with a
message that it is not usable yet. Planned resources: `academic-periods`,
`courses`, `sections`, `section-instructors`, `instructional-events`,
`persons`. The exact resource versions and field mappings still need to be
confirmed against Ellucian's documentation and a test tenant. Until then, use
`sql` with read-only views, or `banner_ssb`.

## What each sync reports

Every sync compares what the SIS returns with what is saved and prints a
summary such as `2386 sections: 3 new, 12 changed, 1 no longer listed`.

- **Changed** means meeting times, room, campus, credits, dates, delivery
  method or instructors changed. The section's *SIS changed* time is set,
  and you can filter on it in the admin.
- **No longer listed** means the section is gone from the SIS, usually
  because it was canceled. It is kept, along with any syllabus, but marked
  as not listed. If it comes back, it is marked listed again.
- `python manage.py prune_instructors` deletes instructor records that
  teach nothing and have no login.

## Writing your own adapter

If your SIS has an API, you can write a small Python package that reads it
directly. Syllabrary finds it through a Python entry point, so you don't
need to change Syllabrary itself. A complete, runnable example is in
[`examples/sis_adapter_example/`](../examples/sis_adapter_example).

### The interface

Subclass `integrations.sis.base.SISAdapter` and implement two methods:

- `list_terms()` returns a list of `TermRecord(code, name, start_date, end_date)`:
  every term the SIS offers that you want in Syllabrary. Dates are
  `datetime.date` objects or `None`.
- `list_sections(term_code)` returns a list of `SectionRecord`, one per class
  section in that term.

`SectionRecord` fields match the sections.csv columns above: `term_code`,
`crn` (the section ID), `subject`, `course_number`, `section_number`,
`title`, `course_title`, `description`, `learning_outcomes` (one outcome per
line; `outcome_lines()` in the same module tidies numbered or bulleted
text), `meeting_times`, `modality`, `instructors` (a tuple of
`InstructorRecord(external_id, name, email)`), `credits`, `location`,
`campus`, `start_date`, `end_date` and `crosslist_group`. Only the first six
are required; the rest default to blank. The same rules apply as for CSV:
section IDs unique within a term, instructor IDs stable, and term codes and
section IDs made of letters, digits, `-`, `_` and `.`.

Optional methods:

- `get_section(term_code, crn)`: override when your SIS can look up one
  section directly; the default searches `list_sections()`.
- `list_departments(term_code)`: return a
  `DepartmentRecord(subject, department, college)` per subject so the default
  department source (`DEPARTMENT_SOURCE=sis`) can fill in departments after
  each sync. See [departments.md](departments.md).

### Course descriptions and outcomes: `wants_description` and `wants_outcomes`

If your SIS needs one extra request per course for its description or
learning outcomes, call `self.wants_description(subject, number)` (or
`self.wants_outcomes(...)`) before fetching, and skip the request when it
returns `False`. During a sync these are replaced with checks against the
database, so only new courses and a few stale ones are fetched each night
(`SIS_DESCRIPTION_REFRESH_DAYS`, `SIS_DESCRIPTION_REFRESH_PER_RUN`). Outside a
sync they always return `True`. Adapters that get descriptions for free can
ignore them.

### Settings

`get_adapter()` creates your adapter with no arguments (tests may pass
keyword arguments, which arrive in `self.options`). Read your own settings
in `__init__`, from environment variables (`os.environ`) or from
`django.conf.settings` with a default
(`getattr(settings, "MYSIS_URL", "")`). Add every setting you read to your
package's README, and keep secrets such as API keys in environment
variables, never in code.

### Errors

Raise an exception with a plain-language message when something is wrong:
a missing setting, a login failure, a timeout. `sync_sis` stops, nothing is
half-saved for that term (each term is saved in one transaction), and the
message appears in the command output and the logs. Don't catch errors just
to return an empty list: an empty list would mark every section in that term
as no longer listed. Never return student data; Syllabrary only needs the
schedule.

### Registering and installing it

1. Register the class in your package's `pyproject.toml`:

   ```toml
   [project.entry-points."syllabrary.sis_adapters"]
   mysis = "syllabrary_sis_example.adapter:ExampleAdapter"
   ```

2. Install the package in the same Python environment as Syllabrary
   (`pip install ./your-package`, or add it to the image on a Docker
   install), and set `SIS_ADAPTER=mysis`.
3. Check it: `python manage.py sync_sis --list-terms` lists the terms without
   saving anything; then run `python manage.py sync_sis --term CODE` for one
   term.

### Testing it

Write tests that give your adapter recorded responses (no live SIS needed)
and check the records it returns, like `tests/test_banner_ssb.py` does for
the Banner adapter. Then, in a test that uses the database, run
`syllabrary.sync.sync(YourAdapter())` and check the terms and sections that
were saved. The example package has a test you can copy.
