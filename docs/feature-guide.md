# How Syllabrary works: a feature guide

This guide walks through everything Syllabrary does, one role at a time:
students and the public, faculty, department chairs, and administrators. Every
screenshot comes from **Example University**, a fictional institution with made-up
people, courses and policies (see [guide-screenshots/](guide-screenshots/README.md)
to rebuild them). Technical words are explained in the
[glossary](glossary.md).

To install Syllabrary, follow the step-by-step [installation guide](INSTALL.md);
for every option in depth, see the
[administration and configuration reference](admin-reference.md).

## Contents

- [The big picture](#the-big-picture)
- [Students and the public](#students-and-the-public)
- [Faculty](#faculty)
- [Inside the LMS](#inside-the-lms)
- [Department chairs](#department-chairs)
- [Helpers: TAs, co-authors and department staff](#helpers-tas-co-authors-and-department-staff)
- [Administrators](#administrators)
- [Accessibility](#accessibility)
- [Feature summary](#feature-summary)

## The big picture

1. **The schedule comes in.** Each night Syllabrary reads terms, sections,
   meeting times, rooms and instructors from the
   [student information system (SIS)](glossary.md#sis), live: from read-only
   views IT staff provide, or Banner 9's public class search. (CSV files
   are the fallback when no direct connection is possible.)
2. **Faculty write.** An instructor signs in, picks their sections and fills in
   a guided, step-by-step form. Course details are already filled in.
   Institution, college and department policies appear automatically.
3. **Syllabi go public.** Publishing puts the syllabus in a searchable public
   library with a permanent link per section.
4. **The LMS links to it.** One course link (or [LTI 1.3](glossary.md#lti-13))
   opens the right syllabus inside each course in the [LMS](glossary.md#lms).
5. **Leaders follow progress.** Chairs and administrators see which sections
   still need a syllabus.

## Students and the public

No sign-in is needed for anything in this section.

### Browse the library

The home page lists every published syllabus as a card with the course code,
title, term, instructors and sections.

![The public home page, titled "Find a course syllabus", with a search box, term and subject filters, and a grid of 13 syllabus cards for Spring 2027 courses such as BIOL 1107 Principles of Biology I and ENGL 1102 English Composition II.](screenshots/guide/student-browse.jpg)

### Search and filter

Search by course title or number, [CRN](glossary.md#crn), or instructor name, and narrow by term
and subject. Filters are ordinary links, so a department can link straight to
"all MATH syllabi for Spring 2027".

![The library filtered to Spring 2027 and the MATH subject, showing College Algebra, Precalculus and Calculus I syllabi.](screenshots/guide/student-search.jpg)

### Read a syllabus

A syllabus page opens with the schedule facts from the SIS: instructors,
section and CRN, meeting times, delivery mode, room, credit hours, dates and
when it was last updated. Below that come the syllabus sections, with an "On
this page" list to jump between them, and a **Print or save as PDF** button.
Shared policy text from the institution, college or department appears in its
section ahead of anything the instructor wrote.

![A published College Algebra syllabus for Spring 2027: a header panel with instructor Sam Sample, section 01, CRN 20010, meeting time, room and credit hours, followed by the course description, learning outcomes, required materials, grading, an attendance table, and the shared academic integrity, accessibility, Title IX and writing support statements.](screenshots/guide/student-syllabus.jpg)

One syllabus can cover several identical sections. All of them are listed at
the top, each with its own CRN and meeting time. Once a syllabus has been
revised, the header also shows its version number and a link to its version
history.

### Version history

Every published version of a syllabus stays public. The **Version history**
page lists them newest first, with the date, the instructor's note on what
changed, and the lines added and removed in each section. Students,
departments and auditors can see whether and how a syllabus changed during the
term.

![The version history for College Algebra, Spring 2027: version 2, marked current, with the note "Moved 5% from quizzes to the group project and added the calculator to required materials", followed by the lines added to Required materials and the grading lines removed and added; below it, version 1, the first published version.](screenshots/guide/student-version-history.jpg)

Each earlier version can be read in full. A notice at the top says it is an
archive and links to the current version.

![Version 1 of the College Algebra syllabus, with a yellow notice saying when it was published, that it is kept as an archive and is not the current syllabus, and links to the current version and to what changed.](screenshots/guide/student-archived-version.jpg)

### On a phone

Every page works on small screens. Wide tables scroll inside their own box.

![The College Algebra syllabus on a phone-sized screen, with the header details stacked in a single column.](screenshots/guide/student-phone.jpg)

### Instructor pages

Instructor names link to a page listing that person's published syllabi by
term. If the institution has turned on faculty CVs and the instructor has made
theirs public, the CV appears there too, and a **CV** link appears beside
their name at the top of each of their syllabi. A **Faculty CVs** page in the
site menu lists everyone who has shared a CV. Instructors with nothing
published and no public CV have no page, so the site is not a staff directory.

![The instructor page for Alex Example, Associate Professor of English, with a short biography, education, positions, teaching areas, scholarship, service and awards, followed by a list of their published syllabi.](screenshots/guide/student-instructor.jpg)

### A section with no syllabus yet

Each section's permanent link (`/s/<term>/<CRN>/`) always works. Before the
syllabus is published, it explains that and points to other syllabi in the
same subject and term.

![A page saying the syllabus for ENGL 1101 section 03, CRN 20007, Spring 2027, has not been posted yet, with a link to browse other ENGL syllabi.](screenshots/guide/student-not-posted.jpg)

## Faculty

Faculty sign in with **Sign in** in the header, or come straight from
their LMS course (see [Inside the LMS](#inside-the-lms)).

### My syllabi

**My syllabi** is the faculty home page. Each syllabus shows its status
(draft, submitted or published), whether it has changes not yet published,
its sections, and buttons to edit, preview or view it, and to copy it to
another term. Published syllabi link to their version history. When a new
term has sections waiting and there are syllabi from an earlier term, a
**New term?** box at the top offers to
[copy a whole term](#copy-a-whole-term) at once.

Each syllabus also has an **Add to your LMS course** box with every section's
permanent link and a **Copy link** button. The link works even before the
syllabus is published (it says the syllabus isn't posted yet), and it always
opens the latest published version, so it never needs updating. The same box
appears on the review page, right before publishing.

**Sharing** lets the instructor give someone else (a TA or co-author) access
to that one syllabus; see [Sharing a syllabus](#sharing-a-syllabus).
Syllabi you teach with someone else, or that were shared with you, are listed
too, with the owner's name.

Two clean-up buttons sit in red: **Delete draft** removes a syllabus that was
never published (after a confirmation), and **Discard changes** puts a
published syllabus's working copy back to the current public version.

At the bottom, **Start a syllabus** lists the instructor's own sections that
don't have one yet. Tick one section, or several identical sections of the
same course, and choose where it starts in the **Start from** list: the
template, your most recent syllabus for the same course, or any one of your
earlier syllabi, from any course and term. Courses that still have sections
waiting are listed first. A copy from a different course keeps your own
policies and text but takes the course description and learning outcomes from
the new course. If you have no syllabi yet, the list is not shown and the new
syllabus starts from the template.

![The My syllabi page for Alex Example: an ENGL 1102 draft for Spring 2027 with Edit, Preview, Copy to another term and Delete draft buttons; a published ENGL 1101 syllabus for Fall 2026 marked "Changes not published", with a Version history link, a Discard changes button; each with an Add to your LMS course box showing its section links and Copy link buttons; a collapsed How to add the link to your LMS course panel; and a Start a syllabus form listing two Spring 2027 ENGL 1101 sections and a Start from list set to "My most recent syllabus for the same course".](screenshots/guide/faculty-my-syllabi.jpg)

### Sharing a syllabus

The **Sharing** page lists everyone who can work on the syllabus: the owner,
every instructor of record (co-instructors of a team-taught section can edit
and publish without being added), department editors, and the people it is
shared with. Add someone by email or username, choose **Edit drafts** (they
change the text, you publish) or **Edit and publish**, and optionally an end
date. **Remove** takes access away at once. Administrators can turn faculty
sharing off in Site settings. Details: [access.md](access.md).

![The Sharing page for Alex Example's ENGL 1102 syllabus: the owner and administrators listed under Automatically, Lee Office under Through department access, Jamie Helper shared with "Edit drafts" until May 7, 2027 with a Remove button, and the form to share with someone else.](screenshots/guide/faculty-sharing.jpg)

### The step-by-step editor

The editor shows one template section per step, with the institution's help
text for that step. The list on the left shows every step with a tick once
it's filled in, and a progress bar. **Save draft** keeps your work;
**Save and continue** moves on. You can jump to any step at any time.

If you change something and then select another step, a link in the menu, or
any other link before saving, a dialog asks whether to **Save and leave**,
**Leave without saving** or **Stay on this page**. Closing the tab or
reloading shows the browser's own "Leave site?" warning.

The course description is already filled in from the catalog, and so are the
course's learning outcomes when your SIS or an administrator provides them
(see [templates.md](templates.md#learning-outcomes)). The course schedule is
required in the starter template.

![Step 3 of 15, Course description, with help text saying it starts with the catalog description, a formatting toolbar, the prefilled ENGL 1102 catalog description, and Back, Save draft and Save and continue buttons. A step list on the left shows 4 of 12 sections filled in, with ticks beside the finished steps and padlocks beside the three locked policy sections.](screenshots/guide/faculty-editor-text.jpg)

### Formatting

Text sections have a toolbar for headings, bold, italic, bulleted and numbered
lists, links and tables, with keyboard shortcuts (Ctrl+B, Ctrl+I, Ctrl+K).
Text pasted from Word or a web page keeps that structure and drops everything
else. Other sections are simple lists: one learning outcome, textbook or
grading category per line.

![Step 4 of 15, Learning outcomes, a plain text box with one outcome per line and help text asking for measurable verbs.](screenshots/guide/faculty-editor-list.jpg)

### Starting text from the department

A department (or college, or the institution) can provide suggested wording
for a section. It appears already filled in, and the instructor can change it.

![Step 8 of 15, Attendance and participation, prefilled with the Department of English's suggested attendance text, which the instructor can edit.](screenshots/guide/faculty-editor-starting-text.jpg)

### Locked policy text

Sections the institution has locked show the approved text and can't be
changed. Nothing to do but read it and move on. In the starter template the
institution policy sections (academic integrity, accessibility and
accommodations, nondiscrimination) are locked, and their text comes from the shared
sections administrators add, so every syllabus gets the same approved wording
automatically.

![Step 9 of 15, Academic integrity, marked "Added by your institution", showing Example University's locked honor code statement, credited to Example University, with no text box.](screenshots/guide/faculty-editor-locked.jpg)

### Shared text plus your own

Some sections combine both: locked text from the institution, college or
department appears first, labeled with its source, and the instructor can
add their own text below it.

![Step 14 of 15, Other course policies, showing a Writing support statement provided by the College of Arts and Sciences, followed by an empty "Your text" box with the formatting toolbar.](screenshots/guide/faculty-editor-shared.jpg)

### Review and publish

The last step shows the whole syllabus with an **Edit** link on every
section. Required sections that are still empty are listed at the top and
must be filled in before publishing. **Preview public page** shows exactly
what students will see. Then **Publish** (or **Submit for review**, if the
institution has review turned on).

![The review page for the ENGL 1102 draft, listing the two required sections still to fill in (Instructor information and Course schedule), then each section of the syllabus with an Edit link, and the Add to your LMS course box with the section link.](screenshots/guide/faculty-review.jpg)

### Revise a published syllabus

Published syllabi can be edited at any time, and the edits stay private until
the instructor publishes again. Students keep seeing the current version in
the meantime. The last step becomes **Review and publish your changes**: it
shows exactly what changed since the published version, line by line, and
takes an optional **What changed and why** note for the public history.
Publishing makes a new numbered version, and every LMS link and section link
shows it at once. If the institution requires review, the changes wait for
approval while the current version stays public.

![The Review and publish your changes page for ENGL 1101, Fall 2026, showing that the attendance policy changed: the old sentence struck through in red and the new one, which adds "Two late arrivals count as one absence", in green.](screenshots/guide/faculty-review-changes.jpg)

### Copy a syllabus to a new term

**Copy to another term** starts a new syllabus from an earlier one. Pick
sections of the same course in another term; everything you wrote is copied,
while the schedule details, locked policies and institution text update for
the new term. The copy starts as a draft.

![The Copy ENGL 1101 to another term page, offering the two Spring 2027 ENGL 1101 sections as checkboxes, with a reminder to check dates and the course schedule after copying.](screenshots/guide/faculty-copy-forward.jpg)

### Copy a whole term

**Copy a whole term** (from the **New term?** box on My syllabi, or from
**Copy to another term**) copies all of an instructor's syllabi from one term
into their sections in another, in one step:

1. Pick the term to copy from and the term to copy into. The likeliest pair
   is already chosen.
2. **Show what will be copied** lists every new draft before anything
   happens. Each new section is matched to the instructor's earlier syllabus
   for the same course. When there were several (an online and an in-person
   version, say), the one with the same delivery mode wins, then the same
   section number. Sections of the same course share one new syllabus, as
   before; **Make a separate syllabus for each section** gives each its own.
   Cross-listed sections share one only when the schedule cross-lists them.
3. Untick any you'd rather start another way, then **Copy**. The results list
   each new draft with an Edit link.

Sections that already have a syllabus are skipped and listed, and courses with
no earlier syllabus are listed so they can be started from the template. Each
copy is a draft until the instructor checks and publishes it, and the copy is
recorded in the audit trail (`syllabus.bulk_copied`, plus `syllabus.created`
for each draft).

![The Copy a whole term page for Alex Example: Fall 2026 chosen as the term to copy from and Spring 2027 as the term to copy into, a checkbox to make a separate syllabus for each section, and a preview offering one new draft for ENGL 1101 sections 01 and 02, copied from the Fall 2026 syllabus, with a Copy 1 syllabus button; below it, ENGL 1102-01 listed under Already have a syllabus.](screenshots/guide/faculty-copy-term.jpg)

### Help and the quick start

**Help** in the menu opens short "How do I…" answers: starting a syllabus,
filling in steps, copying one syllabus or a whole term, sharing, publishing,
changing a published syllabus, version history, deleting drafts, adding the
link to the LMS, CVs, and who to contact. The answers follow the site's
settings: with review turned on they say **Submit for review**, and the
sharing and CV answers appear only when those features are on. The contact
answer uses the **help contact** from Site settings.

Every faculty page (My syllabi, the editor, review, copying, sharing,
deleting, My CV) has a **How do I…** panel at the top with the questions that
fit that page.

![My syllabi with the How do I… panel open, listing How do I start a syllabus, copy all my syllabi into a new term at once, let a co-instructor or TA work on a syllabus, publish my syllabus and add my syllabus to my LMS course, with links to all help topics and the one-page quick start; below it, the New term? box.](screenshots/guide/faculty-help-panel.jpg)

The **one-page quick start** (`/help/quick-start/`) puts the six steps on a
single printable page, with the site's own address, for workshops, new-faculty
orientation or a department email. **Print or save as PDF** prints it on one
letter-size page. A sample from the fictional Example University is in
[faculty-quick-start.pdf](faculty-quick-start.pdf); print your own from your
site so it shows your address and help contact.

![The Faculty quick start page: the Syllabrary logo, six numbered boxes (Sign in, Start or copy, Fill in each step, Review and publish, Add it to your LMS course, Change it any time) and a More help line with the help page address.](screenshots/guide/faculty-quick-start.jpg)

### My CV (optional)

When the institution turns CVs on, faculty get a **My CV** page. They can fill
in a simple structured CV (title, department, biography, website, education,
positions, teaching areas, scholarship, service, honors), upload a PDF, or
both. Nothing is public until they tick **Show my CV publicly**, and their
email is shown only if they choose. Anything they fill in counts, even just a
title, and the page says plainly if a CV marked public has nothing in it yet.
The form reminds them to leave out personal details, and PDF uploads are
checked for accessibility tags. Students find the CV from the instructor's
name (or the **CV** link) on any of their syllabi, or from **Faculty CVs** in
the site menu. The same unsaved-changes warning as the editor applies.

![The My CV form with fields for title, department, short biography and website, and checkboxes to show the CV publicly and to show the email address.](screenshots/guide/faculty-cv.jpg)

## Inside the LMS

With the LTI 1.3 connection set up, one **Syllabus** link in the course menu
does everything. It works in D2L Brightspace, Canvas, Moodle and Blackboard
Learn. (These screenshots come from real LTI launches against a simulated
LMS.)

### Students

Students see their section's published syllabus right inside the course. They
need no Syllabrary account and are never asked to sign in.

![The College Algebra syllabus shown inside the LMS, with a note in the header that links open in a new tab.](screenshots/guide/lms-student.jpg)

### Instructors

Instructors see the same page with a **For instructors** box: the syllabus's
status and an **Edit your syllabus** button that opens the editor in a new
tab, already signed in.

![The College Algebra syllabus inside the LMS with a For instructors box saying the syllabus is published, an Edit your syllabus button, and a link to change which sections the course is linked to.](screenshots/guide/lms-instructor.jpg)

### Linking a course the first time

If Syllabrary can't tell which sections an LMS course belongs to, the first
instructor to open the link picks them from their own sections, once. From
then on, everyone in that course sees that syllabus. Institutions whose LMS
course codes include the term and CRN can skip this step entirely with a
mapping rule.

![A Link this course to your sections page inside the LMS, listing Alex Example's sections as checkboxes.](screenshots/guide/lms-link-course.jpg)

Instructors can also add a syllabus link anywhere in their course (a module or
a content page) through the LMS's own "add content" tools, using LTI Deep
Linking.

### Without LTI: paste the section link

No LMS setup is needed to start. The permanent section link from **My
syllabi** works as an ordinary web link in any LMS. **How to add the link to
your LMS course**, at the bottom of My syllabi and the review page, walks
instructors through it: in D2L Brightspace, **Content**, a module, **Upload /
Create**, **Create a Link**, paste the link, and tick **Open as External
Resource**; in other LMSs, add a web link that opens in a new tab.

![The How to add the link to your LMS course panel, open, with numbered D2L Brightspace steps, a note for other learning management systems, and a note on combined courses.](screenshots/guide/faculty-lms-howto.jpg)

Compared with the LTI connection, each instructor adds the link to each course
every term, and the syllabus opens on the Syllabrary site rather than inside
the LMS.

## Department chairs

A chair is any signed-in person an administrator lists as chair of a
department. Chairs don't need admin rights. They see their department's
courses as set on the [Departments page](#departments-and-chairs), including
single courses moved there from other subjects.

### Compliance dashboard

**Compliance** shows, for one term, how many of the department's sections
have a published syllabus, and which are in review, still a draft, or not
started. Filter by term, subject, instructor and status. Published titles link
to the syllabus. **Download CSV** exports the list, with instructor emails, for
follow-up. Canceled sections are left out automatically.

![The Syllabus compliance dashboard for the Department of English, Spring 2027: 42% of sections have a published syllabus (3 of 7), a colored progress bar, counts for published, in review, draft and not started, and a table of seven ENGL sections with their instructor and status.](screenshots/guide/chair-compliance.jpg)

## Helpers: TAs, co-authors and department staff

Someone a syllabus is shared with sees it in their own **My syllabi**, marked
"Shared with you" with the owner's name. With **Edit drafts** they can edit
every step; the review page explains that publishing is up to the owner, and
there is no Delete draft button.

![My syllabi for Jamie Helper, a teaching assistant: Alex Example's ENGL 1102 draft marked "Shared with you (edit drafts, until May 7). Owner: Alex Example", with Edit and Preview buttons and the Add to your LMS course box.](screenshots/guide/ta-my-syllabi.jpg)

A **department or college editor** (for example a department assistant, or a
chair or dean an administrator has given editing rights) gets the
**Compliance** dashboard for their area, with **Start**, **Edit** and
**Review** links in an Actions column. A syllabus they start belongs to the
section's instructor of record. With **Edit and publish** they can also
publish and approve syllabi waiting for review.

![The compliance dashboard for Lee Office, the English department assistant, filtered to sections not yet published: three ENGL 1101 sections with Start links and an ENGL 1102 draft with an Edit link.](screenshots/guide/assistant-compliance.jpg)

## Administrators

Administrators have everything chairs and faculty have, plus the admin area
and five extra menu items: **Get started**, **Site check**, **Import
schedule** (or **Schedule sync**, once the schedule comes in automatically),
**LMS setup** and **Admin**.

### Get started

**Get started** is a setup checklist for a new site: name the site and add a
logo and color, review the syllabus template, add the institution's policy
statements, connect the course schedule (live from the SIS, or a CSV upload
until a connection exists), let instructors sign in, and
(optionally) connect the LMS. Each item links to the page that does it and
is ticked once it is done. You can come back to it any time.

Once setup is done, the same page links to **Start a new term** and **Site
check** under *After setup*.

![The Get started checklist for Example University with every step ticked: site name and logo, the 15-section Starter syllabus template, policy statements, two terms imported, 10 instructors who can sign in, and one LMS connection registered.](screenshots/guide/admin-get-started.jpg)

### Start a new term

Each term, **Start a new term** walks an administrator through getting it
ready: check the site is healthy, load the term's schedule, check its dates,
review the template and the shared policy text, make sure every instructor
can sign in, tell faculty their syllabi are open, and follow progress on the
compliance dashboard. Steps that Syllabrary can check tick themselves (for
example "23 sections loaded" or "14 of 23 sections have a published
syllabus"); the rest have a **Mark done** button, remembered per term. The
note-to-faculty step has the term's instructor list as a spreadsheet and a
message ready to copy into an email. See [new-term.md](new-term.md).

![The Start a new term checklist for Spring 2027: five of nine steps done. Loading the schedule, every subject having a department, the term dates and instructor sign-in have ticked themselves, the template review is marked done by admin, and the note to faculty shows a ready-to-copy message.](screenshots/guide/admin-new-term.jpg)

### Site check and health alerts

**Site check** shows, for each setting and job, green (good), yellow (check
this), red (needs fixing) or gray (not used): which version is running and
whether this is the production site or a test copy, debug mode, the secret key,
allowed web addresses, HTTPS and HSTS, the certificate's expiry date, updates
(the last automatic update and whether a newer release is waiting), single
sign-on (including when its client secret expires, so sign-in never breaks
by surprise), the schedule sync, departments (subjects with no department),
email, the health alerts job, backups, their offsite copies, the monthly
backup restore test, the audit trail, the time zone, database updates, the
database, and shared text waiting to be republished. Each item says what it found and links to the
documentation on how to fix it. A button sends the administrator a test
email. The same summary appears as a **Site health** line at the top of the
admin home page, so a problem is visible without opening Site check.

Every hour, the `check_health` job checks the things that can break without
anyone touching them (the schedule sync, backups and their offsite copies,
the restore test, the SSO secret's expiry, the certificate, database updates
and the audit trail) and emails the administrators when one goes
wrong, again each day while it lasts, and once more when it is fixed. Email
goes through your institution's mail relay; setting it up is a one-time request to
IT. See [site-health.md](site-health.md).

On a **test copy** (`SYLLABRARY_ENVIRONMENT=test`), every page shows a
**TEST SITE** banner at the top, so nobody mistakes it for the real site,
and search engines are asked not to list it. IT staff try each new version
there first; see [Running Syllabrary](operations.md).

![The Site check page on the Example University demo copy: a summary of 13 good, 3 to check, 2 to fix and 3 not used, then one card per check, starting with the version and environment (production). Debug mode and the secret key are red because the demo runs in development mode; Updates is gray because no update job has reported on the demo copy; the schedule sync, departments, email, backups, their offsite copies, the backup restore test and the audit trail are green.](screenshots/guide/admin-site-check.jpg)

### Connections and the data map

**Connections** puts every system Syllabrary exchanges data with on one page:
the class schedule, the instructor directory, departments and colleges,
single sign-on, the LMS, email, and the scheduled jobs. Each card says
whether the connection is working, when it last ran and the last error, with
links to the pages that already manage it.

![The Connections page on the Example University demo copy: a summary (4 working, 2 to check), an Open the data map button, then one card per connection with its status, last run, links and, where offered, a Refresh now or Send me a test email button.](screenshots/guide/admin-connections.jpg)

Each connection has its own page, where an administrator can:

- **run it now**, where that is quick and safe: sync the schedule from IT's
  views or a saved Banner copy, refresh the instructor directory or the
  department table, run the health check, or send a test email;
- **upload a CSV file** as a fallback: the schedule's terms.csv and
  sections.csv, the instructor directory, or the department table, for when
  no live connection is possible yet or for a one-off fix;
- **change its settings**: column and attribute names, which terms to sync,
  on/off switches, who gets alerts, the expected job times, and each LMS
  connection's course mapping. A change made here wins over the server
  setting, says who made it, can be undone with **Go back to the server
  setting**, and is recorded in the audit trail.

Passwords, keys and other secrets are never shown (only "Set" or "Not set")
and never changed here, and settings that decide who can sign in can be
changed only by a superuser. Other administrators need the **Can see and
manage connections** permission. See [connections.md](connections.md).

![The instructor directory's connection page: its status, read from an SQLite database view standing in for the IT department's, with a Refresh now button; a Fallback: upload the instructor directory as a CSV file form; the settings form with each column name; and a read-only table of the server settings, where the database account shows only Set and the authorization header Not set.](screenshots/guide/admin-connection-directory.jpg)

![The Scheduled jobs page: a table of sync_sis, sync_directory, check_health, record_backup, verify_audit_log and prune_audit_log with what each does, when it runs, its last run and a Check now button for check_health; below it, settings for the nightly sync time and the backup and certificate warnings.](screenshots/guide/admin-connection-jobs.jpg)

The **data map** shows where every piece of data comes from and where it
goes: outside systems on the left, Syllabrary's records in the middle, and
the mail relay on the right. Select a system to manage its connection, or a
record to see only what feeds it. Below the picture, one table per system
lists every field: the SIS view or CSV column, Banner field, directory column, sign-in
attribute or LMS launch value; whether Syllabrary copies it, matches on it or
lets it decide something; the Syllabrary field it ends up in; and a **Change**
link to the setting that controls it. The whole map downloads as a CSV file.

![The data map overview: six outside systems on the left (Student information system, Instructor directory, Department table, Single sign-on, LMS, One-off imports), each joined by colored lines to the Syllabrary records it feeds in the middle (Term, Course, Section, Instructor, Directory person, Department, College, User account, Single sign-on link, LMS course link, LMS user, Syllabus, Health alert), and Health alert joined to the Mail relay on the right.](screenshots/guide/admin-data-map.jpg)

![The data map's field tables filtered to the Instructor record: rows such as the sections view's instructor_ids copied to Instructor: SIS ID, the directory's email column copied to Directory person: email and Instructor: email, and the sign-in email attribute matched to User account: email and Instructor: email, each with a Change link.](screenshots/guide/admin-data-map-fields.jpg)

### Institution-wide compliance

Administrators see every department, with a per-department breakdown.

![The compliance dashboard for all of Example University in Spring 2027, with totals across every department.](screenshots/guide/admin-compliance.jpg)

### Schedule sync

The schedule is meant to come in by itself: a nightly sync reads it live from
read-only views IT staff provide, or from Banner's class search (or, as a
fallback, from a nightly CSV export). Once it does, the **Schedule sync**
page shows:

- when the last sync ran, and whether it worked (with the error if not);
- when the next one is due, with a warning if one is missed;
- for Banner, when each term was last saved from Banner;
- what changed: new sections, changed ones (with what changed, such as the
  room, meeting times or instructor) and sections no longer listed;
- the recent runs, each also kept in the audit trail.

Uploading CSV files is there as **Manual upload**, for a one-off correction
before the next sync. When an instructor directory is set up (see
below), its status is on this page too.

![The Schedule sync page: the last nightly sync worked at 2:15 a.m., the next is scheduled for 2:15 a.m. tomorrow, the instructor directory box shows 9 of 10 instructors matched and 1 waiting for an administrator, the department table box shows 6 departments with every subject placed, and the changes list two new sections, three changed sections (meeting times and room, instructor, modality) and one no longer listed, above the recent runs and a link to upload files by hand.](screenshots/guide/admin-schedule-sync.jpg)

To give faculty a head start in the first term, existing Word and PDF syllabi
can be imported in bulk with `python manage.py import_syllabi`. It matches
each file to its sections, sorts the text into template sections by heading,
and leaves the results as drafts for faculty to check. See
[importing.md](importing.md).

### Fallback: upload a schedule by hand

**Manual upload** (from **Schedule sync**) takes the term and section CSV
files from the browser, to correct something before the next sync. Before any
connection exists (for a pilot), the same page is in the menu as **Import
schedule**, with a note that a live connection is the better way. Existing
terms and sections are updated; nothing is deleted.

![The Manual upload page: a note that the schedule comes in automatically from a read-only view of the SIS database and that uploads are only to correct something before the next sync, then file inputs for terms and sections, a description of the required columns, and a reminder never to upload student records.](screenshots/guide/admin-import.jpg)

### Instructors and logins

**Admin, Instructors** lists everyone in the schedule. Select instructors and
choose **Create logins for selected instructors** to give them local
usernames and passwords (shown once).

![The Instructors list in the admin, with names, SIS IDs, emails and linked logins.](screenshots/guide/admin-instructors.jpg)

### Instructor directory

Some schedules, such as Banner's public class search, don't give every
instructor's real ID or institutional email. IT staff can then provide an
**instructor directory**: a table of each instructor's SIS ID, email, and the
ID single sign-on sends, best as a read-only database view or a web address
(a nightly CSV file is the fallback). Syllabrary reads it after every schedule sync and matches it
to the schedule, by ID, then email, then a name only one person has.
Matched instructors get the directory's email, and single sign-on uses the
directory to give each person their own courses.

The **Instructor directory** page (linked from **Schedule sync**) shows when
it was last read and lists the instructors teaching now who couldn't be
matched safely, with the reason and the likely rows, so an administrator can
pick the right one or mark them as not in the directory. Those choices are
kept, and every refresh and choice is in the audit trail. See
[instructor-directory.md](instructor-directory.md).

![The Instructor directory page: the last refresh worked, 11 people are in the directory, 9 of 10 instructors teaching this term or later are matched, and Jordan Demo is waiting for an administrator, with two directory rows named Jordan Demo to choose from, above the recent refreshes.](screenshots/guide/admin-instructor-directory.jpg)

### Access and reassigning syllabi

**Admin, Access grants** gives someone access to one syllabus, a department
or a college, as **Edit drafts** or **Edit and publish**, with an optional
end date. Grants can also be added on a department's, college's or
syllabus's admin page. **Reassign syllabi** (linked from the compliance
dashboard) moves syllabi from one person to another, for example when an
instructor leaves, and **Match owners** gives syllabi to their current
instructor of record. Schedule syncs do that automatically when an instructor
changes. Every grant and move is in the audit trail. See
[access.md](access.md) for every situation.

![The Access grants list in the admin: jamie.helper with Edit drafts on the ENGL 1102 Spring 2027 syllabus until May 7, 2027, and lee.office with Edit drafts for all of the Department of English.](screenshots/guide/admin-access-grants.jpg)

![The Reassign syllabi page with From, To and Term fields and a Show what would move button, and the Match owners form below.](screenshots/guide/admin-reassign.jpg)

### Branding and switches

**Admin, Site settings** holds the institution name, site title, logo and its
alt text, header color, footer, and switches for review before publishing,
faculty sharing and faculty CVs.

![The Site settings form showing Example University's name, title, color and footer, with the Require review and Faculty CVs checkboxes.](screenshots/guide/admin-site-settings.jpg)

### The syllabus template

**Admin, Syllabus templates** defines the steps faculty fill in: each
section's title, help text, kind (formatted text, list, materials, grading or
policy), and whether it is required, locked or public. New sites start from
a neutral **Starter syllabus template** (`load_starter_template`) with the
sections most syllabi carry; its institution policy sections are locked and
take their wording from shared sections. See [templates.md](templates.md).

![The template editor for the Starter syllabus template, with its description and the first template section, Course information, showing its title, key, kind, order, checkboxes for required, locked and public, and help text.](screenshots/guide/admin-template.jpg)

### Shared syllabus text

**Admin, Shared syllabus text** holds text that the institution, a college or a
department adds to a template section of every syllabus it covers, either
locked or as editable starting text.

![The Shared sections list with six entries, such as Academic integrity and Accessibility and accommodations for all of Example University, Arts and Sciences writing support for a college, and Nursing clinical attendance for the Department of Nursing, showing which section each applies to and its mode.](screenshots/guide/admin-shared-sections.jpg)

### Departments and chairs

The **Departments** page (from **Get started**, or the link on **Schedule
sync**) shows which department and college each subject and course belongs
to. The best source is the IT department's official table, read live from a
database view (or web address) after every schedule sync. On Banner,
departments also fill themselves in from the course catalog until then. A
CSV file, dropped nightly or uploaded by an administrator, is the fallback. The sync
only fills gaps, so anything placed by hand stays put. On the page an
administrator can:

- place **subjects that need a department** (new subjects in the schedule),
  with the official table's suggestion already chosen;
- move a whole subject, or **a single course** (for example a cross-listed
  course), to another department;
- add, rename, **merge** and **retire** departments, and change their college;
- see where a choice made here **differs from the official table**, and
  switch to the table's answer with one button.

Chairs' dashboards, department editors' access and department and college
shared text follow each change at once, and every change is in the audit
trail. See [departments.md](departments.md).

![The Departments page: the department table was last read today; COMM, a new subject with one section, waits for a department with a Place button; PSYC 3500 is kept in Psychology although the official table says Mathematics, with a Use the official table button; and the six departments with their college, subjects, single courses, chairs and current sections.](screenshots/guide/admin-departments.jpg)

Opening a department shows its subjects (each with a **Move** menu), its single
courses, its name, college and the names the official table uses, and
**Merge** and **Retire**.

![The Department of History page: subject HIST with a Move menu, ENGL 2111 moved here by an administrator with a link to let it follow its subject again, a box to move another single course here, the name and college form, and Merge or retire.](screenshots/guide/admin-department-edit.jpg)

**Admin, Departments** is where chairs and department editors are chosen. The
department's shared sections can be edited on the same page.

![The Department of English in the admin, with subject ENGL, the College of Arts and Sciences, Riley Doe as chair, and the department's English attendance starter shared section below.](screenshots/guide/admin-department.jpg)

### Syllabi and review

**Admin, Syllabi** lists every syllabus with its owner and status. When review
is turned on, filter by **Submitted for review** for first submissions, or by
**Changes waiting for review** for revisions to published syllabi, read each
one, and use **Publish selected syllabi**. Approved changes become the next
public version, with the instructor's note.

When an administrator changes shared text, a department's subjects or courses,
or a template section, every published syllabus in a current term whose public
text changes gets a new version automatically, noted "Institution, college or
department text updated". Instructors' unpublished changes stay private, and
syllabi in terms that have ended keep their archived wording. Very large
changes (more than 200 syllabi) are finished with the `republish_shared_text`
command; the admin page says when.

![The Syllabi list in the admin, with course, owner, status, updated and published dates, and filters by status, term and subject.](screenshots/guide/admin-syllabi.jpg)

### LMS setup

**LMS setup** lists the values an LMS administrator needs to register
Syllabrary as an LTI 1.3 tool.

![The Connect an LMS page listing the domain, launch URL, OpenID Connect login URL, redirect URL, keyset URL and Deep Linking URL, and the registered Example LMS platform.](screenshots/guide/admin-lms-setup.jpg)

The values the LMS gives back go into **Admin, LMS connections**, along with an
optional rule that maps LMS course codes to term and CRN. After the first
launch, the page shows what the LMS sent, to help write that rule.

![The Example LMS platform in the admin, with issuer, client ID, deployment ID, authentication and keyset URLs, and a mapping source of context_label with a term and CRN pattern.](screenshots/guide/admin-lti-platform.jpg)

### The admin home

Everything else lives in the admin: terms, courses, sections (with a filter
for sections the SIS no longer lists), colleges, faculty CVs, LTI keys and
users. A **Site health** line at the top repeats the Site check summary and
links to it.

![The Syllabrary admin home: a red Site health line reading "2 problems to fix, 3 to check" with a link to Site check (the demo runs in development mode), then the Setup, Content and People sections.](screenshots/guide/admin-home.jpg)

### Two-factor sign-in

Accounts that sign in with a Syllabrary username and password (rather than
your institution's single sign-on) can add a second step: a six-digit code
from an authenticator app such as Microsoft Authenticator, Google
Authenticator or Duo Mobile. By default it is **required for administrators**
and optional for everyone else (`TWO_FACTOR_REQUIRED`: `admins`, `everyone`
or `off`). The first time an administrator signs in, Syllabrary walks them
through scanning a QR code and gives them ten one-time recovery codes to
print. **Two-factor sign-in** in the account menu lets anyone get new
recovery codes, move to a new phone, or turn it off when it isn't required.
If someone loses their phone and their codes, IT runs
`python manage.py reset_two_factor <username>`. People who sign in through
single sign-on use your institution's own multi-factor instead. See
[security.md](security.md).

![The Set up two-factor sign-in page: three steps (get an authenticator app, scan the QR code or type the setup key, type the six-digit code) and a Turn on two-factor sign-in button.](screenshots/guide/admin-two-factor-setup.jpg)

## Accessibility

Syllabrary is built to meet WCAG 2.1 AA, for both the people writing
syllabi and the people reading them:

- Server-rendered HTML with real headings, labels and landmarks, and a skip
  link on every page.
- Everything works by keyboard. The formatting toolbar is a single Tab stop
  (arrow keys move between buttons; Alt+F10 jumps to it).
- Tables faculty build get proper column headers; wide tables scroll in a
  labeled region on small screens.
- Text contrast of 4.5:1 or more, including the institution's header color,
  which the admin warns about.
- The editor works without JavaScript; faculty type plain text and blank
  lines become paragraphs.
- Faculty CV PDFs are checked for accessibility tags on upload.

## Feature summary

| Feature | Who uses it | Where |
|---|---|---|
| Public library with search and filters | Everyone | Home page |
| Permanent link per section | Everyone, LMS | `/s/<term>/<CRN>/` |
| Print or save as PDF | Everyone | Syllabus page |
| Instructor pages and CVs (optional) | Everyone, faculty | Instructor names, **My CV** |
| Guided step-by-step editor with prefilled schedule data | Faculty | **My syllabi** |
| Formatting toolbar (headings, lists, links, tables) | Faculty | Editor |
| One syllabus for several identical sections | Faculty | **Start a syllabus** |
| Copy forward to a new term | Faculty | **Copy to another term** |
| Copy a whole term at once, with a preview | Faculty | **Copy a whole term** on My syllabi |
| "How do I…" help on every faculty page, and a printable quick start | Faculty | **Help**, `/help/quick-start/` |
| Required-section check and preview | Faculty | Review step |
| Review before publishing (optional) | Admins | Site settings, Admin, Syllabi |
| Public version history and archived versions | Everyone | **Version history** on a syllabus |
| Private edits republished with a change note | Faculty | Review step |
| Locked and editable shared text by institution, college or department | Admins | Admin, Shared syllabus text |
| Compliance dashboard and CSV export | Chairs, department editors, admins | **Compliance** |
| Co-instructors edit the same syllabus | Faculty | Automatic, from the schedule |
| Share one syllabus (edit drafts, or edit and publish; optional end date) | Faculty, admins | **Sharing**, Admin, Access grants |
| Department and college editors and approvers | Admins | Admin, Access grants |
| Department mapping: subjects and single courses per department, merge and retire, subjects with no department, differences from IT's official table (database view or web address, Banner catalog, or a CSV as a fallback) | Admins, IT staff | **Departments**, `sync_departments` |
| Reassign syllabi; ownership follows the instructor of record | Admins, schedule sync | **Reassign syllabi** |
| Nightly schedule sync from read-only SIS views or Banner 9 class search; CSV files (nightly or uploaded) as the fallback | Admins | **Schedule sync** (or **Import schedule**), `sync_sis` |
| Sync status: last run, result, changes, next run | Admins | **Schedule sync** |
| Start a new term checklist with live status | Admins | **Get started**, Start a new term |
| Site check: green, yellow or red for each setting and job | Admins, IT | **Site check** |
| Every connection in one place: status, last run, run now, adjustable settings (secrets never shown), CSV upload as a fallback | Admins, IT | **Connections** |
| Data map: every field from each outside system to Syllabrary, as a picture and tables | Admins, IT | **Connections**, Data map |
| Health alerts by email (failed sync or backup, expiring certificate, audit trail, failed update) | Admins, IT | `check_health`, hourly |
| Site health line on the admin home page | Admins | Admin |
| Automatic weekly updates with an emailed report, and rollback if an update fails | IT staff | `syllabrary.sh schedule-jobs` |
| Instructor directory from IT staff (database view or web address; CSV file as a fallback), matched to the schedule and used at sign-in | Admins, IT staff | **Instructor directory**, `sync_directory` |
| Bulk import of existing Word and PDF syllabi | Admins | `import_syllabi` |
| LTI 1.3 launch and Deep Linking | Students, faculty, LMS admins | **LMS setup**, Admin, LMS connections |
| Branding and theme overrides | Admins | Site settings, `THEME_DIR` |
| Local usernames and passwords (no IT integration needed) | Faculty, admins | Admin, Instructors |
| Two-factor sign-in with an authenticator app (required for local admin accounts by default) | Everyone with a local account | Account menu, **Two-factor sign-in** |
| Single sign-on (SAML 2.0 or OpenID Connect) | Everyone who signs in | [single-sign-on.md](single-sign-on.md) |
| Audit trail of sign-ins, publishing and admin changes | Admins, IT security | Admin, Audit events |
| Language | Everyone | English only; translation support is planned |
