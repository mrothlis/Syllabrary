# Templates, formatting and shared sections

## Templates

A template is an ordered list of sections. Each section is one step in the
faculty editor. Manage them in the admin under **Syllabus templates**.

| Kind | Faculty enter | Shown as |
|---|---|---|
| Formatted text | Text with the formatting toolbar | Headings, paragraphs, lists, links, tables |
| Institution policy statement | Same, usually locked | Same |
| List, Required materials, Grading | One item per line | A bulleted list |

A section marked **locked** can't be edited by faculty. It shows its
boilerplate, if any, and the locked shared text for that section (see below),
so it fills itself in. Locked sections are never counted as missing, and any
text an instructor typed there earlier (for example, from an imported Word
file) is no longer shown. Use this for institution policy statements.

## Formatting

The toolbar offers headings (shown as level 3 and 4, below the section title),
bold, italic, bulleted and numbered lists, links (`https:`, `http:` and
`mailto:` only) and tables with a heading row. Pasted text from Word or a web
page keeps only those. Everything else (styles, colours, images, scripts) is
removed by an allow-list sanitizer when it is saved and again when it is shown.

Accessibility: the toolbar is one Tab stop (arrow keys move between buttons;
Alt+F10 jumps to it from the text), Tab always leaves the text area, table
headings get `scope="col"`, and wide tables scroll inside a labelled region on
small screens. Without JavaScript, faculty type plain text and blank lines
become paragraphs.

## Shared sections

Shared sections let the institution, a college or a department add the same
text to many syllabi without copying it into each one.

1. On the **Departments** page ([departments.md](departments.md)), give each
   department its subject prefixes (for example `ENGL, WRIT`) and its college;
   these are the same departments the compliance dashboard uses. On Banner
   they fill themselves in from the course catalog. A course belongs to the
   department that lists its subject, unless a single course was moved to
   another department there, and to that department's college. Moving a
   subject or course gives the affected published syllabi a new version with
   the right shared text.
2. Under **Shared syllabus text**, add the text. Choose a college or a department
   (leave both blank for the whole institution), the template section it goes into, and a mode:
   - **Locked**: shown on every syllabus it covers, above the instructor's own
     text. Faculty see it in the editor but can't change it. When several
     levels have locked text for the same section, all of it is shown,
     institution first, then college, then department. Locked text counts as
     filling in a required section.
   - **Editable**: the starting text for faculty, who can change it. When
     several levels have editable text for a section, the most specific one
     (department over college over institution) is used. It is copied into a
     syllabus when the syllabus is started, so later edits to the shared text
     don't change syllabi already started.

Locked text is read live, so editing it updates every syllabus at once,
including published ones. Turn a shared section off with **Active** to stop
using it without deleting it.

In the starter template, **Academic integrity**, **Accessibility and
disability services** and **Nondiscrimination and Title IX** are locked: add
the approved statements as institution-wide locked shared sections and they
appear on every syllabus automatically. Until you do, faculty see a note that
the text is coming. **Student support and mental health resources** and
**Other course policies** stay editable, as a home for college and department
text plus the instructor's own additions.

## The starter template

A new install loads a neutral **Starter syllabus template** that suits most
colleges and universities (setting `SYLLABRARY_STARTER_TEMPLATE`, default
`generic`). `python manage.py load_starter_template` creates it. Sections, in
order: course information, instructor information (required), course
description, learning outcomes, required materials, course schedule
(required), grading, attendance and participation, academic integrity†,
accessibility and disability services†, nondiscrimination and Title IX†,
student support and mental health resources, use of AI tools, other course
policies, and changes to the syllabus († locked; text comes from shared
sections). It contains no policy wording from any institution, state or
system: edit titles, help text and which sections are required in
**Admin → Syllabus templates** to match your own rules.

Running the command again only adds sections that are missing from the
template. It keeps every change you made in the admin (titles, help text,
order, required and locked) and never removes sections you added. To put back
the original titles, help text and settings, run it with `--reset`. That
undoes your edits to those sections, and published syllabi in current terms
get a new version if their section titles change.

## University System of Georgia example

`python manage.py load_usg_template` creates an optional example template for
institutions in the University System of Georgia, following USG Academic &
Student Affairs Handbook 2.8.1 (check it against the current handbook). To
load it instead of the generic starter on a new install, set
`SYLLABRARY_STARTER_TEMPLATE=usg`. Sections, in order: course description,
instructor information*, learning outcomes, required materials, grading,
attendance, use of AI*, academic integrity†, accessibility and
accommodations*†, Title IX*†, Core IMPACTS*, additional policies* and course
schedule (* optional, † locked). Running it again, and `--reset`, work the
same way as for the starter template.

## Learning outcomes

Each course can carry its official learning outcomes. A new syllabus starts
with them in the **Learning outcomes** section (instructors can still edit
them), just as the course description comes from the catalog. They come from:

- **Banner 9:** set `BANNER_SSB_OUTCOMES=true`. The sync reads the
  "Learning Objectives" on the class search's **Syllabus** tab (Banner form
  SCASYLB), one request per course, refreshed like descriptions. This is
  public information: anyone can see it in Banner's Browse Classes.
- **Read-only views or CSV files:** an optional `learning_outcomes` column in
  the sections view or `sections.csv`.
- **Any SIS, or to correct them:** `python manage.py import_learning_outcomes
  outcomes.csv` with columns `subject,number,learning_outcomes`. Put one
  outcome per line inside the cell, or separate them with ` | `. Numbers and
  bullets are removed. Use `--dry-run` first.
- **By hand:** Admin, Courses.

Drafts that already exist aren't changed automatically. `python manage.py
prefill_drafts` fills blank description and learning-outcome sections in
drafts that were never published (add `--term 2027SP`, your own term code, to limit it, and
`--dry-run` to preview). It never replaces anything an instructor wrote.

## Copying a syllabus forward

Faculty can start a new syllabus from an earlier one in two ways:

- **Start a syllabus** copies their most recent syllabus for the same course
  by default. The **Start from** list also offers the template and every one
  of their earlier syllabi, from any course. A copy from a different course
  takes the description and learning outcomes from the new course's catalog
  text. Faculty with no syllabi yet don't see the list; they start from the
  template.
- **Copy to another term** on any of their syllabi lets them pick sections of
  the same course in another term.

Everything the instructor wrote is copied. Schedule details come from the new
sections, and locked shared text is always current. The new syllabus starts as
a draft and records which syllabus it was copied from.
