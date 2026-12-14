# Adding instructor emails

Some schedule sources, such as Banner's public class search, list instructor
names and IDs but no email addresses. Syllabrary works without them, but
emails help in two ways:

- Instructor logins are named after the email address (`riley.doe`) rather
  than the SIS ID.
- When you add single sign-on later, emails are how accounts are matched.

This page is for a one-time import. To keep emails right automatically, ask
IT staff for the [instructor directory](instructor-directory.md) instead: a
table Syllabrary reads after every schedule sync, which also matches single
sign-on.

Emails are not shown on public pages unless you turn on **Show instructor
emails publicly** in Admin, Site settings, or an instructor chooses to show
theirs on their CV page.

## 1. Get a list

The best source is an export from your HR or IT office, or from the SIS
itself, with each instructor's SIS ID and institutional email. A list by name also
works if you have no IDs.

If you copy addresses from your institution's public online directory instead,
check your institution's rules for reusing directory information first, and
keep the copy only as long as you need it.

## 2. Save it as a CSV

```csv
external_id,name,email
900000001,Alex Example,alex.example@example.edu
,"Doe, Riley",riley.doe@example.edu
```

- `email` is required.
- `external_id` is the SIS person ID (the Banner ID for Banner). It is the
  surest match.
- `name` is used when there is no ID. Use either "First Last" or
  "Last, First". Middle initials and accents are ignored.

## 3. Import it

```sh
python manage.py import_instructor_emails emails.csv --dry-run   # check first
python manage.py import_instructor_emails emails.csv
```

The command reports how many it updated and which rows it skipped:

- names it could not find
- names shared by more than one instructor (add the ID for those)
- addresses that aren't valid

It never replaces an email that is already set unless you pass `--overwrite`.
Later SIS syncs keep imported emails when the SIS has none.

After importing, delete the CSV, or store it where your institution keeps
personnel data.
