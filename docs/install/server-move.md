# Moving Syllabrary to a new server

Use this when the old server is being retired, re-platformed or moved to a
cloud VM. The whole move is a backup on the old server and a restore on the
new one; people see minutes of downtime, at a time you choose. This exact
procedure runs in the project's CI on every change to the install script
(`.github/workflows/server-move.yml`), so it is known to work.

Before you start:

- You need the newest **backup file** from the old server and, if backups are
  encrypted, the **backup passphrase** (the file `BACKUP_PASSPHRASE_FILE`
  points at). Without the passphrase an encrypted backup cannot be opened.
- Install the **same Syllabrary release** on the new server that the old one
  runs. `sudo ./syllabrary.sh check` on the old server shows its version.

## On the old server

1. Make a fresh backup and prove it restores:

   ```
   sudo ./syllabrary.sh backup
   sudo ./syllabrary.sh verify-backup
   ```

2. Copy the newest file in `backups/` to the new server (with `scp`, a share,
   or a USB drive). If backups are encrypted, copy the passphrase file too —
   separately from the backup, if you can.

3. Leave the old server running for now. It keeps serving people until the
   very end.

## On the new server

4. Get the code, on the same release as the old server:

   ```
   git clone https://github.com/mrothlis/syllabrary.git
   cd syllabrary
   git checkout vX.Y.Z        # the old server's version
   ```

5. Install as usual (`sudo ./syllabrary.sh setup`, or `install-docker`,
   `configure` and `start` one at a time — see
   [the install guide](linux-docker.md)). Answer `configure` with the **same
   web address** as the old server. Skip creating an administrator: the
   restore brings every login over.

6. Put the backup in:

   ```
   sudo ./syllabrary.sh restore /path/to/syllabrary-DATE.tar.gz --with-files
   ```

   `--with-files` also brings over uploaded files (syllabus attachments,
   logos, CVs). The old server's settings are saved as `.env.from-backup`.

7. Carry the settings that must not change over from `.env.from-backup`:

   ```
   diff .env .env.from-backup
   ```

   Copy at least **`DJANGO_SECRET_KEY`** into `.env` (it signs sessions and
   the LMS link; with a new key, everyone is signed out and the LMS link must
   be registered again). Also copy any `EMAIL_`, `SSO_`, `SIS_`, `LMS_` and
   `BACKUP_` lines the new file doesn't have. Then:

   ```
   sudo ./syllabrary.sh restart
   sudo ./syllabrary.sh smoke-test
   ```

8. Schedule the jobs (backups, health checks, updates, the monthly restore
   test) on the new server — they do not move by themselves:

   ```
   sudo ./syllabrary.sh schedule-jobs
   ```

## The switch

9. Point the web address (DNS) at the new server. With `HTTPS automatic`,
   the new server fetches its own certificate within a minute of the first
   visit after DNS moves; nothing to copy. With `own-certificate`, copy the
   certificate files over first (see the install guide).

10. Watch the new server take traffic (`sudo ./syllabrary.sh logs app`), sign
    in, and open **Site check** in the admin. When all is well:

    ```
    sudo ./syllabrary.sh stop        # on the OLD server
    ```

    Keep the old server off but intact for a week or two, in case something
    was missed, then retire it (`sudo ./syllabrary.sh uninstall` wipes its
    data).

## If something goes wrong

The old server is untouched until step 10: point DNS back at it and start it
again (`sudo ./syllabrary.sh start`), and you are back where you began. Work
done on the new server after the backup was made (new syllabi, new logins) is
only on the new server — that is why the switch is best done at a quiet hour,
right after a fresh backup.
