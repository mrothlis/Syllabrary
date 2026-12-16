# Change request: Syllabrary term update

A template for installing a new Syllabrary version by hand. Most versions
install themselves when automatic updates are on (`AUTO_UPDATES=all` or
`fixes`), and each of those runs is logged on the server and emailed to
administrators; use this for the versions the Sunday job leaves for a person
(a new major version, or one with steps to do by hand), or if your change
process needs a record for every version.

| Field | Answer |
|---|---|
| Title | Update Syllabrary from `[current version]` to `[new version]` |
| Requested by | `[name]`, `[IT team]` |
| Functional owner sign-off | `[registrar, provost's office or academic affairs contact]`, date `[date]` |
| Change type | Standard (repeatable, low risk, automatic rollback) |
| System | Syllabrary syllabus site, `[https://syllabus.example.edu]` |
| When | `[date]`, `[time]` (between terms or outside class hours; about 5 minutes of downtime) |
| Risk | Low. The update backs up first and puts the old version and data back by itself if the site doesn't pass its smoke test. |
| Tested on | Test copy `[https://syllabus-test.example.edu]` on `[date]`, checked by `[name]` |
| Release notes read | `[link to the release on GitHub]`. Steps by hand ("Upgrading"): `[none, or list them]` |

## Steps

1. Announce the window to `[help desk, functional owner]`.
2. On the server: `cd /opt/syllabrary` and do any "Upgrading" steps from the
   release notes.
3. Run `sudo ./syllabrary.sh update --to v[new version]`.
4. **Expected:** `Updated from v[current] to v[new], and every check passed.`
5. Run `sudo ./syllabrary.sh check`. **Expected:** `Everything checked is working.`
6. Open the site: the home page, one published syllabus, and the admin home
   page's **Site health** line.

## If it goes wrong

- **The update says it rolled back:** nothing is lost and the old version is
  running. Close the change as backed out, and report the log lines to the
  project ([SUPPORT.md](../../SUPPORT.md)).
- **A problem is found after the update passed:** run
  `sudo ./syllabrary.sh rollback`. It puts back the previous version and the
  database from just before the update, after saving a copy of the current
  data. Changes made since the update would need to be redone.

## Close-out

| Field | Answer |
|---|---|
| Result | `[completed / backed out]` |
| Version now running | `[from Site check, "Version and environment"]` |
| Completed by, date | `[name]`, `[date]` |
