# Syllabus versions and the public archive

Every time a syllabus is published, Syllabrary keeps that text as a numbered
version. Versions are never edited or deleted by the app, so students,
departments and the system office can see whether and how a syllabus changed
during the term.

## What faculty see

- After a syllabus is published, edits stay private. The public page keeps
  showing the current version until the instructor publishes again from the
  last step, **Review and publish your changes**.
- The review step lists the changes since the published version (lines added
  and removed, section by section) and has an optional **What changed and why**
  note that appears in the public history.
- **My syllabi** marks syllabi with changes not yet published, or changes in
  review, and links to each syllabus's version history.

- **Delete draft** (on My syllabi, after a confirmation) removes a syllabus
  that was never published, for example one started from the template when
  the instructor meant to copy an earlier syllabus. The sections can then be
  started again.
- **Discard changes** on a published syllabus puts the working copy back to
  the current version and withdraws changes waiting for review. Published
  versions are never deleted.
- **Unpublish** (administrators: **Admin → Syllabi**, tick the syllabi,
  choose *Unpublish selected syllabi* in the Action menu, then **Go**) takes a
  syllabus down, for example one posted by mistake. It becomes a draft again:
  its public page, section links and version history stop showing it, but
  nothing is deleted. Publishing it again (by the instructor, or with
  *Publish selected syllabi*) brings it and its version history back.

## What the public sees

- The syllabus page shows the version number and date, and links to the
  **Version history** once there is more than one version.
- The version history lists every version, newest first, with its date, note,
  and the text added and removed compared with the version before it.
- Each archived version can be read in full at
  `/syllabi/<id>/versions/<number>/`, with a notice that it is not the current
  syllabus.
- Sections hidden from the public page (unticked **public** in the template)
  are left out of public comparisons too.

## When review is required

With **Require review** on (Site settings):

- A first submission waits as before; nothing is public until approved.
- Changes to a published syllabus are submitted for review while the current
  version stays public. Admins find them under Syllabi with the filter
  **Changes waiting for review**, and approve them with the action **Publish
  selected syllabi**, which publishes them as the next version with the
  instructor's note.

## Shared and template text

When an administrator changes shared text (Shared syllabus text), a department's
subjects, or a template section, every published syllabus whose public text
changes gets a new version automatically, noted "Institution, college or
department text updated." The instructor's own text in that version comes from
their current published version, so their unpublished or in-review changes
stay private.

Only syllabi the change can affect are checked (those using that template,
or the subjects of that department or college), and only in terms that have
not ended. Syllabi in terms that have ended keep the wording they were
published with: they are the archive. Renaming a department or changing its
chairs changes no syllabus.

If one change affects more than 200 published syllabi, the admin page doesn't
make you wait. It says so, and the syllabi keep their old wording until
someone runs `python manage.py republish_shared_text` on the server (Docker:
`sudo ./syllabrary.sh manage republish_shared_text`; Linux service:
`sudo syllabrary-manage republish_shared_text`). It is safe to run at any
time. Add `--include-ended` to update ended terms too, which replaces their
archived wording with today's.

Published syllabi can't be deleted, because their versions are the public
archive. To take one off the public site, use **Unpublish selected syllabi**
in the admin: it becomes a draft again and its versions are kept.

Syllabi published before versions existed get version 1 the first time their
page is opened.
