# Importing existing syllabi

`import_syllabi` reads a folder of syllabi that already exist as Word (`.docx`)
or PDF files and turns each one into a syllabus for a term. It is meant for a
first term on Syllabrary, or for a test copy: faculty then review and edit the
imported drafts instead of starting from a blank template.

The command needs two extra Python packages, `python-docx` and `pypdf`. They
are in `requirements.txt`; with pip alone, `pip install "syllabrary[import]"`.

## Running it

Sync the term's schedule and load a template first. Then do a dry run:

```sh
python manage.py import_syllabi path/to/folder --term 2027SP --report report.csv
```

Use your own term code after `--term`; it is the `code` from your terms file,
for example `2027SP` (Banner term codes look like `202702`).

A dry run saves nothing. It prints a summary and writes one report line per
file (see below). When the report looks right, import:

```sh
python manage.py import_syllabi path/to/folder --term 2027SP --owner admin --commit
```

| Option | What it does |
|---|---|
| `--term` | SIS term code. Required. |
| `--commit` | Save the syllabi. Without it, nothing is saved. |
| `--create-logins` | Give each section's SIS instructor a login (random password; reset it or use SSO) when they have none, so the syllabus is theirs. |
| `--owner` | Username that owns a syllabus when none of its instructors has a login yet. Without it, those files are skipped. |
| `--publish` | Publish the imported syllabi. The default leaves them as drafts for faculty to check. |
| `--replace` | Delete and replace draft syllabi that already exist for the matched sections. Without it, those sections are skipped. Syllabi that have ever been published are never deleted, because their versions are the public archive: they are skipped and the report says so. |
| `--template` | Template name. Default: the default template. |
| `--fallback` | Section for text that matches no section (default `additional_policies`); `none` leaves that text out. |
| `--description-from` | `catalog` (default) takes the course description from the SIS; `file` keeps the file's own. |
| `--aliases` | JSON file of extra heading patterns (below). |
| `--crn-pattern` | Regular expression for section IDs, in file names and in the text. Default: five digits. For four-digit class numbers use `"(?<!\d)\d{4}(?!\d)"`. |
| `--crn-label` | The word written before a section ID inside a syllabus, such as `"Class Nbr"` or `"Section ID"`. Default: `CRN`. |
| `--course-pattern` | Regular expression for the catalog number after the subject. Default: 3 or 4 digits with an optional letter suffix (`1101`, `210`, `1107K`, `101H`). |
| `--sensitive` | Extra regular expression for data that must not be imported. Repeatable. |
| `--report` | Write the CSV report here. |

Imported syllabi belong to the first SIS instructor of their sections who has a
login. Without one, `--create-logins` makes a login for the SIS instructor;
otherwise the syllabus goes to `--owner`. Ownership always follows the SIS, not
the name in the file. Instructors who sign in later can be given
their syllabi from the admin.

## Matching files to sections

Files are matched by the section IDs in their names (CRNs in Banner; class
numbers or section IDs elsewhere), for example
`ENGL 1101_01_20001_Doe_Spring2027.docx`:

- Every section ID in the name counts, so one file can cover several sections,
  including cross-listed courses (`ENGL1101_WRIT1101_20001_20044.docx`).
- If the name also gives a course, a section ID that belongs to another course
  is left out and noted; this catches typos.
- With no section ID in the name, a section ID written after its label near
  the start of the text is used, for example "CRN 20001" or, with
  `--crn-label "Class Nbr"`, "Class Nbr: 20001". The ID must match
  `--crn-pattern`.
- Course codes are a subject of 2 to 5 letters followed by the catalog number
  (`ENGL 1101`, `HIST210`, `BIOL-1107K`). If your catalog numbers look
  different, set `--course-pattern`.
- With no section ID at all, a file is matched by course and instructor
  surname, but only when that picks out one section.
- Each section gets one syllabus. Files are read originals first ("name (1)"
  copies last) and Word before PDF, so the best copy wins and later copies are
  reported as duplicates.

### Checks against the SIS

Every matched file is also checked, and the result goes in the report's
`checks` column. These checks never change the match; they list files to look at:

- `instructor matches`: the SIS instructor's surname appears in the file name
  or near the start of the text.
- `instructor mismatch`: the file names a different instructor (first and
  last name) from the SIS list. The syllabus still goes to the SIS instructor.
- `instructor not named in the file`, `no named instructor in the SIS`
  (TBA or staff).
- `course mismatch`: the first course code near the start of the text isn't the
  section's course. Often a typo or a copied syllabus; sometimes a prerequisite.

## Sorting the text into sections

The command finds the file's headings (Word heading styles; in PDFs, short
lines that match a known heading) and "Label:" lines such as `AI Policy:`,
and puts what follows into the matching template section. Known headings
include the common names for description, instructor information, learning
outcomes, materials, grading, attendance, use of AI, academic integrity,
accessibility, nondiscrimination (including Title IX), schedule and policies.

- **Schedule details** (meeting times, room, credit hours, modality, CRN) are
  dropped: they come from the SIS.
- **Course description** comes from the SIS catalog, and the file's own
  description text is dropped, so every section of a course shows the
  official wording. Use `--description-from file` to keep the file's text
  instead (the catalog description still fills in when a file has none).
- **Shared text**: a part that copies a locked template section or an active
  locked shared section (85% of its words, in order) is dropped, because that
  text is already shown on every syllabus. Set up institution statements as
  locked shared sections *before* importing.
- **Everything else** goes to the fallback section under its original heading,
  so nothing is lost silently. The summary lists the most common such
  headings: they show what your template may be missing.
- List, materials and grading sections get one line per item; table heading
  rows are dropped. Text sections keep paragraphs, lists, tables and sub-headings.

### Extra heading patterns

If your syllabi use headings the command doesn't know, add them in a JSON file
and pass it with `--aliases`. Patterns are regular expressions matched against
the whole heading, lower-cased, with numbering and "(if applicable)" removed.
They are checked before the built-in ones.

```json
{"aliases": {"schedule": ["calendar of topics", "weekly plan"],
             "additional_policies": ["classroom expectations"]}}
```

Use `"@sis"` as the key to drop a heading's text, and `"replace": true` to use
only your patterns.

## The report

The CSV has one row per file: outcome, course, section IDs, how it was
matched, owner, sections filled, headings sent to the fallback, shared text
dropped, schedule details and file descriptions dropped (they come from the SIS), required sections still empty, and notes.
It names headings and counts only and never copies syllabus text, so it can be
shared to plan clean-up.

Outcomes: `would import` (dry run), `imported as draft`, `published`,
`unmatched`, `unreadable` (other formats, damaged files, PDFs without a text
layer; save `.doc` and `.pages` files as `.docx`), `skipped: duplicate`, and
`skipped: sensitive data`.

## Sensitive data

A file that appears to contain a Social Security number (or matches a
`--sensitive` pattern) is not imported at all. The report says which kind of
pattern matched but not where or what. Check those files by hand.

## Limits

- Text extracted from PDFs loses layout: tables come through as lines and may
  wrap. Word files import much more cleanly.
- Images, text boxes, headers and footers are not imported.
- Always look at a sample of the imported drafts before publishing.
