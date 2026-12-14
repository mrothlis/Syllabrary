# Faculty CVs (optional)

Syllabrary can host faculty CVs on public instructor pages, next to the
syllabi each person teaches. The feature is **off by default**.

## Turning it on

In the admin, open **Site settings** and tick **Faculty CVs**. You can also set
the largest PDF faculty may upload (5 MB by default, up to 20 MB). CV PDFs are
stored in the database, so no shared file storage is needed and they are
included in your normal database backups.

Turning the setting off again hides every CV and PDF at once; nothing is
deleted.

## What faculty see

Signed-in faculty whose account is linked to an instructor record get a
**My CV** link in the header. There they can:

- fill in a simple structured CV (title, department, short biography,
  website, education, positions, teaching areas, scholarship, service,
  honors), any of which can be left blank;
- upload a PDF version, after confirming they have checked it is accessible
  and free of private information;
- choose whether the CV is public (off until they tick it), and separately
  whether their email address is shown (also off by default);
- remove the PDF or delete the whole CV.

## Public instructor pages

Each instructor has a page at `/instructors/<id>/`, linked from the
instructor names on every syllabus. It lists their published syllabi by term,
and their CV if CVs are on and they made theirs public.

Students find CVs in three places:

- the instructor's name at the top of each of their syllabi;
- a **CV** link beside that name, shown when the instructor has a public CV;
- the **Faculty CVs** page (`/instructors/`, in the site menu when CVs are
  on), which lists everyone who has shared a CV.

A CV is shown once it is marked public and has anything in it: a title or
department alone is enough. If a faculty member ticks **Show my CV publicly**
with nothing filled in, the page tells them it isn't shown yet and why. Instructors with no
published syllabi and no public CV have no page (it returns 404), so the site
is not a directory of everyone in the SIS. The SIS person ID never appears.

## Privacy

Only what a faculty member types or uploads is shown, and only after they opt
in. The form reminds them not to include a home address, personal phone,
date of birth or anything about students. Admins can review CVs under
**Faculty CVs** in the admin and untick **public** to take one down.

## Accessibility

The structured CV is rendered as ordinary HTML with headings and lists, so it
meets the same WCAG 2.1 AA bar as the rest of the site. PDFs are extra: the
upload page explains how to save a tagged PDF and run an accessibility
checker, and requires faculty to confirm they have done so. Each upload is
checked automatically for a PDF structure tree (accessibility tags); if none
is found, the faculty member is warned and the admin list shows it. This check
cannot prove a PDF is fully accessible, so point faculty to your institution
accessibility office for anything more.
