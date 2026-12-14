# Syllabus compliance dashboard

The dashboard at **Compliance** (`/manage/compliance/`) shows, for one term,
how many sections have a published syllabus and which still need one. Use it
to follow up with departments before registration opens, when many systems
expect a public syllabus for every section.

## Who can see it

- **Administrators** (accounts with *Staff status*) see every section.
- **Department chairs** see only their department's courses: its subject
  prefixes, plus or minus any single courses moved on the
  [Departments page](departments.md). To set one up, make sure the department
  exists (see [departments.md](departments.md)), then choose its chairs in
  **Admin → Departments**. A chair needs a sign-in,
  but not staff status. Anyone listed as a chair of at least one department
  gets the **Compliance** link in the menu.
- **Department and college editors** (people with an access grant for a
  department or college, see [access.md](access.md)) see that area, with
  **Start**, **Edit** and **Review** links in an Actions column. Chairs who
  should also edit or approve need such a grant. Administrators see the
  Actions column for every section.

Departments, their subjects and colleges are filled in from the SIS course
catalog (Banner class search) or the IT department's official department table after
every schedule sync, and managed on the **Departments** page
(`/manage/departments/`): move a subject or a single course, add, rename,
merge or retire departments, and place subjects that have none. See
[departments.md](departments.md). The sync only fills gaps, so your changes
stay. Choose chairs in **Admin → Departments**.

Departments are optional. Without them, the dashboard groups by subject and
only administrators can open it.

## What it counts

Each section listed in the course schedule for the chosen term gets one
status, from its syllabus:

| Status | Meaning |
|---|---|
| Published | Its syllabus is public. |
| In review | Submitted, waiting for a reviewer (only when review is turned on). |
| Draft | The instructor has started a syllabus but not submitted it. |
| Not started | No syllabus covers the section yet. |

A syllabus that covers several sections counts for each of them. Sections a
schedule sync no longer finds (usually canceled ones) are left out; see
[sis-adapters.md](sis-adapters.md). The percentage is published sections out
of all sections in view, rounded down, so 100% means every section is done.

The term picked by default is the earliest one that hasn't ended yet.

## Filters and export

Filter by term, department, subject, instructor name and status. The status
filter narrows the section list but not the totals above it. **Download CSV**
exports the sections in view, including instructor email addresses (from the
schedule import) for follow-up. The file holds contact details, so keep it
inside your institution.
