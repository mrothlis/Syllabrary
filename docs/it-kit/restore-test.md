# Restore test checklist (once a year)

The server already proves the backup file restores every month
(`verify-backup`, into a scratch database). This yearly test proves the
**whole path people would really use**: the off-server copy, the passphrase
in the vault, and a person following the steps. Do it on the **test copy**
(or a throwaway server), never on production. About an hour.

| | Step | Done |
|---|---|---|
| 1 | Pick last night's production backup from where IT keeps the off-server copies (not the copy on the production server). Note its file name: `[syllabrary-DATE.tar.gz.enc]` | ☐ |
| 2 | Get the backup passphrase from `[your password manager or vault]`. If nobody can find it, **stop**: that is the finding, and fix it first. | ☐ |
| 3 | Copy the backup to the test server's `/opt/syllabrary/backups/`. | ☐ |
| 4 | Put the passphrase in a file on the test server and point `BACKUP_PASSPHRASE_FILE` in its `.env` at it. | ☐ |
| 5 | `sudo ./syllabrary.sh restore backups/[file]`. **Expected:** it finishes and starts the site. | ☐ |
| 6 | `sudo ./syllabrary.sh check`. **Expected:** `Everything checked is working.` (notes are fine). | ☐ |
| 7 | Open the test site: a published syllabus from last term shows, an administrator can sign in, and **Site check** shows the version. | ☐ |
| 8 | Write down how long steps 1 to 7 took: `[minutes]`. This is your real recovery time. | ☐ |
| 9 | Put the test copy back the way it was, or refresh it from production ([operations.md](../operations.md#refresh-the-test-copy-from-production)). | ☐ |

**Record:** date `[date]`, done by `[name]`, backup used `[file]`, result
`[restored / problems: ...]`, recovery time `[minutes]`.

On Azure, AWS or Google Cloud, the database platform's own restore replaces
steps 3 to 5: restore the database to a new server at last night's time,
point a test copy's `DATABASE_URL` at it, and continue from step 6.
