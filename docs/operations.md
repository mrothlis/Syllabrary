# Running Syllabrary: environments, updates and patches

For the IT staff who run Syllabrary after it is installed. It covers how to
keep a test copy next to production, how updates and rollbacks work on each
install path, how each layer gets its security patches, and what to do when.
The summary for IT leaders is in [For IT leaders](for-it-leaders.md).

## Contents

1. [The short version](#the-short-version)
2. [Dev, test and production](#dev-test-and-production)
3. [Refresh the test copy from production](#refresh-the-test-copy-from-production)
4. [Updating, and going back](#updating-and-going-back)
5. [Automatic updates](#automatic-updates)
6. [The smoke test](#the-smoke-test)
7. [Keeping it patched](#keeping-it-patched)
8. [Maintenance calendar](#maintenance-calendar)
9. [Fewest moving parts, least access](#fewest-moving-parts-least-access)
10. [When something goes wrong](#when-something-goes-wrong)

## The short version

On the recommended install (Linux with Docker, [the Docker guide](install/linux-docker.md)):

| Once | Every week (automatic) | When an email says so |
|---|---|---|
| `sudo ./syllabrary.sh setup` (or `schedule-jobs` on an existing server), keeping the suggested **automatic updates: all** | Security patches, fix releases and feature releases install themselves on Sunday: each backs up first, runs the smoke test, undoes itself if the site stops working, and emails administrators. Ubuntu patches the server itself every day. | A release the Sunday job left for a person (a new major version, or steps to do by hand): do the steps, then `sudo ./syllabrary.sh update`. With a test copy, update it first. |

Everything else (backups, health checks, the schedule sync) runs on its own
and emails administrators only when something needs a person. The admin home
page shows a one-line **Site health** summary, and **Site check** has the
details, including the last update.

## Dev, test and production

| Copy | Who uses it | Needed? | `SYLLABRARY_ENVIRONMENT` |
|---|---|---|---|
| **Production** | Faculty, students, the public | Yes | `production` (the default) |
| **Test** | IT staff, and the registrar's or academic affairs' office to try a new release or setting first | Strongly recommended | `test` |
| **Development** | Only someone changing Syllabrary's code | Not needed to run Syllabrary. Code changes belong in the project (a pull request), not in a local copy | `development` |

The rules that keep this light:

- **The same image everywhere.** Test and production run the same release
  image ([releases.md](releases.md)); only the settings differ. Nothing is
  built or changed by hand on a server, so what passed on test is exactly
  what goes to production.
- **Settings only in the environment.** Every setting is an environment
  variable (or the `.env` file the helper scripts write), listed in
  [`.env.example`](https://github.com/mrothlis/syllabrary/blob/main/.env.example)
  and the [settings reference](admin-reference.md#4-settings-reference).
  Test and production differ only in their `.env`: the web address, the
  secret key, the database, the single sign-on registration, and
  `SYLLABRARY_ENVIRONMENT`. Never copy production's secret key to test.
- **A test copy says so.** With `SYLLABRARY_ENVIRONMENT=test`, every page
  shows a **TEST SITE** banner, search engines are asked not to list it
  (`X-Robots-Tag: noindex`), emails are marked `[Syllabrary TEST]`, and the
  Site check page shows which copy it is. Nobody mistakes it for the real
  site.
- **Promote, don't rebuild.** A new release goes to test first. Once it
  passes its smoke test and someone has clicked through it (a faculty
  member's editor, a published syllabus, the LMS link), run the same update
  on production.

A test copy can be small: the same kind of server as production at the
smallest size, or a second Docker Compose folder on another small VM. It
doesn't need its own single sign-on at first (local logins work), and can
read the same read-only schedule views as production.

## Refresh the test copy from production

Do this before testing a new release, so you test against real data, and
at least once a term.

On a Docker Compose install:

1. On production, make a backup and copy it to the test server (see
   [Part 15 of the Docker guide](install/linux-docker.md#152-keep-a-copy-somewhere-else)).
   The test server needs production's backup passphrase to open it: put it
   in a file on the test server and point `BACKUP_PASSPHRASE_FILE` at it, or
   make the backup with a passphrase both servers share.
2. On the test server, restore it:

   ```sh
   cd /opt/syllabrary
   sudo ./syllabrary.sh restore backups/syllabrary-DATE.tar.gz.enc
   ```

   (Not `--with-files`: the test copy keeps its own settings.)
3. Make it a safe test copy:

   ```sh
   sudo ./syllabrary.sh manage prepare_test_copy
   ```

   It refuses to run unless this copy is set to `test` or `development`. It
   signs everyone out, replaces the LMS signing key (so the test copy doesn't
   hold production's private key), clears one-time LTI launch records, and
   clears production's backup and alert history so the Site check page
   describes the test copy.

   Add `--anonymize` if people who shouldn't see personal details will use
   the test copy: it also replaces every login's email and name (except
   administrators'), instructor and directory emails and sign-in IDs with
   made-up values, deletes faculty CVs, and deletes the audit trail copied
   from production. Syllabi, courses and instructor names stay: they are
   public on production anyway. After `--anonymize`, single sign-on on the
   test copy can't match people to instructors until the next directory sync.

On other install paths, restore production's database backup with your
database tools, then run `python manage.py prepare_test_copy` the same way.

## Updating, and going back

What each install path does when you update to a new version:

| Install path | Backs up first | Checks the site after | Rolls back by itself | Undo later |
|---|---|---|---|---|
| Linux with Docker (`syllabrary.sh update`) | Yes, always; no backup, no update | Yes: health check, then the smoke test | **Yes**: the old version and the pre-update database | `syllabrary.sh rollback` |
| Linux without Docker (`syllabrary-service.sh update`) | Yes, with a database on the same server | Yes: health check, then the smoke test | **Yes** (with a database elsewhere: the code only) | `syllabrary-service.sh rollback` |
| Windows Server with IIS (`install.ps1`) | No: the database team's backup | Yes: health check, then the smoke test | No: the installer stops and says how to go back | By hand ([guide](install/windows-iis.md#9-updating)) |
| Azure, AWS, Google Cloud | The database platform's automatic backups | The platform's health probe on `/healthz` | The platform keeps the previous revision | Switch back to the previous revision ([Azure](install/azure.md#10-updating), [AWS](install/aws.md#12-updating), [Google Cloud](install/google-cloud.md#10-updating)) |

On the Docker path, `update` does this, in order:

1. Backs up the database, settings and data folder. If that fails, it stops.
2. Writes down what it is about to do in `backups/last-update.txt`.
3. Switches to the new release and downloads its image (and the newest
   patch of the PostgreSQL image).
4. Starts it, which applies any database changes.
5. Runs the smoke test, up to three times.
6. If any of that failed: puts back the old version, empties the database
   and loads the backup from step 1, starts it and runs the smoke test
   again. It then stops with an error, so a script or a person notices.

`sudo ./syllabrary.sh rollback` does step 6 later, by hand, for the last
update, after making a safety backup of the current data (anything changed
since the update would otherwise be lost).

Database changes in Syllabrary only ever move forward, which is why going
back always restores the backup made before the update instead of trying to
undo the change in place.

## Automatic updates

On Linux with Docker, `schedule-jobs` (and `setup`) runs
`sudo ./syllabrary.sh update --auto` every Sunday at 3:30 AM. What it
installs is `AUTO_UPDATES` in `.env`:

| `AUTO_UPDATES` | Installs |
|---|---|
| `all` (suggested) | Security patches; fix releases at once; feature releases of the same major version once they have been out `AUTO_UPDATE_WAIT_DAYS` days (7), so problems other colleges find are fixed first |
| `fixes` | Security patches and fix releases (`1.2.0` to `1.2.1`, same pre-release label) |
| `security` (what servers set up before this existed do) | Security patches of the version installed; never a new version |
| `off` | Nothing. The job still checks which release is newest, for the Site check page |

The rules that keep it safe:

- **It never installs a new major version** (`1.x` to `2.0`), whose notes
  may need changes on your side.
- **It never installs a release whose notes have an "Upgrading" part**
  (steps to do by hand), and **never skips past one** to a later release:
  it stops there and emails administrators what to do. Fix releases have no
  steps by hand, by the project's [version rules](releases.md#version-numbers).
- **Every install is the normal `update`**: back up first, smoke test after,
  and the old version and its data put back by itself if the check fails.
- **It reports every run** to Syllabrary (`manage.py record_update`): the
  **Updates** line on Site check shows the last run, the setting and the
  newest release. Administrators get an email when it installed something,
  held a release back (once per release), undid a failed update, or failed.

**With a test copy:** set production to `fixes` and the test copy to `all`.
Feature releases then reach test a week after release (the wait) and you
install them on production with `sudo ./syllabrary.sh update` once the
functional owner has had a look. Or set both to `all` and production's
`AUTO_UPDATE_WAIT_DAYS=14`, so test always gets a release a week before
production.

**Other install paths** don't have automatic version updates yet. Linux
without Docker and Windows get their operating system and Python patches
from the system's own updates; install new versions each term with the
update command for your path ([Updating, and going back](#updating-and-going-back)).
On Azure, the [one-click template](install/azure.md) adds a weekly job that
restarts Syllabrary on the newest build of its version.

## The smoke test

```sh
sudo ./syllabrary.sh smoke-test                            # Docker
sudo deploy/linux/syllabrary-service.sh smoke-test         # Linux service
python manage.py smoke_test --url https://syllabus.example.edu   # anywhere
```

It changes nothing. It asks the running site for `/healthz` (the web server
and database answer), checks every database update is applied, opens the
home page and checks the security policy header is sent, fetches the
stylesheet (static files work), opens the sign-in page, and checks that the
administration pages ask visitors to sign in. Each line says `OK` or
`FAIL`; the command exits with an error if anything failed, so monitoring
or a deployment pipeline can use it. The update commands run it for you.

## Keeping it patched

Each layer, who patches it, and how:

| Layer | Docker on Linux | Linux service | Windows with IIS | Cloud platforms |
|---|---|---|---|---|
| Server operating system | Ubuntu/Debian `unattended-upgrades` (on by default) installs security updates daily; reboot when `/var/run/reboot-required` exists, in your usual window | Same | Windows Update / WSUS / Intune, like your other servers | The platform |
| Docker Engine | Its apt repository: patched with the OS updates above | Not used | Not used | The platform |
| Python, OS packages inside the image | The project's weekly rebuild; installed by `update --patches-only` (Sundays with `schedule-jobs`) | Python from the OS: patched with the OS | Install Python's patch release over the old one (every two months or so), then rerun the installer | Weekly rebuild (Container Apps, ECS), or redeploy from source (Cloud Run) |
| PostgreSQL | `update` and `update --patches-only` pull the newest 17.x image | Patched with the OS | Your database team | The managed database service patches itself |
| Django and Python packages | Come with each Syllabrary release (maintainers merge Dependabot's updates and release) | Same: installed by `update` | Same: installed by the installer | Same |
| Syllabrary itself | Automatic with `AUTO_UPDATES=all` or `fixes`; otherwise `update` (each term, or when an advisory says so) | `update` | Installer | Redeploy |

**Stay informed with one click.** On the repository's GitHub page, **Watch**,
**Custom**, tick **Releases** and **Security alerts**. That is the only
subscription needed: security fixes come as releases with an advisory.

## Maintenance calendar

| When | What | Who | Effort |
|---|---|---|---|
| Hourly (automatic) | Health check; email administrators if a sync or backup failed, the certificate is expiring, a database update is waiting, or the audit trail was altered | The server | None until an email arrives |
| Nightly (automatic) | Backup (copied offsite when `BACKUP_OFFSITE_DEST` names a place), audit clean-up, schedule sync | The server | None |
| Weekly (automatic) | Updates as `AUTO_UPDATES` allows (security patches, fix and feature releases), with backup, automatic rollback and an email; OS security updates daily | The server | None until an email arrives |
| Monthly (automatic) | Restore the newest backup into a scratch database and check it (`verify-backup`); email on failure | The server | None until an email arrives |
| Monthly | Glance at **Site check** (it watches the offsite copies and the restore test); reboot if the OS asks for it | IT staff | 15 to 30 minutes |
| Each term, between terms | Refresh test from production; if automatic updates don't install releases, install the newest release on test, check it, install it on production | IT staff, with the functional owner checking test | 30 minutes (automatic updates on) to 2 hours |
| Each term, before classes | **Start a new term** checklist: new term codes, template and policy text, chairs, faculty reminder | Functional owner (registrar or academic affairs) | 1 to 3 hours, not IT |
| Each year | Review who is an administrator; renew the certificate if it doesn't renew itself; check the supported-versions table (restore tests run monthly by themselves) | IT staff and functional owner | 1 to 2 hours |
| When an advisory arrives | With automatic updates at `fixes` or `all`, the fix release installs itself the next Sunday; to install it sooner, `sudo ./syllabrary.sh update` (test first if time allows) | IT staff | None to 30 minutes |

## Fewest moving parts, least access

What Syllabrary needs, and what it doesn't:

- **Three parts**: the app, a PostgreSQL database, and HTTPS in front
  (Caddy in the Docker setup, or your own load balancer). No cache server,
  queue, search engine, file storage service or separate worker.
- **No inbound access to other systems.** It reads the schedule from two
  read-only database views (or Banner's public class search), and
  optionally a read-only directory view. Give the database account `SELECT`
  on those views only ([sis-adapters.md](sis-adapters.md#read-only-database-views-sql)).
- **The app container**: runs as an ordinary user, with no Linux
  capabilities, `no-new-privileges`, and a **read-only filesystem** (only
  its data folder and an in-memory `/tmp` can be written). The database
  isn't reachable from outside the server, and the app listens only on the
  server itself unless you change `APP_PORT`.
- **Outbound**: the SIS views or Banner, your mail relay, your identity
  provider, and GitHub's container registry (`ghcr.io`) for updates. That's
  all; it sends no data to the project or anyone else.
- **Data**: course and instructor information only, no student records
  ([security.md](security.md#what-syllabrary-stores)).

## When something goes wrong

1. **The site is down or broken after an update**: it should already have
   rolled back. If it didn't, run `sudo ./syllabrary.sh rollback`.
2. **The site is down at another time**: `sudo ./syllabrary.sh check` says
   what is wrong and how to fix it; `sudo ./syllabrary.sh logs app` shows
   the errors.
3. **You suspect a security incident** (an account misused, data changed or
   exposed): follow your institution's incident process and tell your
   information security office right away. The audit trail
   ([security.md](security.md#logs-and-the-audit-trail)) shows who did what
   and when; `python manage.py verify_audit_log` shows whether anyone
   tampered with it. To shut the site off quickly while you look:
   `sudo ./syllabrary.sh stop` (data is kept).
4. **You found a vulnerability in Syllabrary**: report it privately
   ([SECURITY.md](../SECURITY.md)), not in a public issue.
5. **Help**: [SUPPORT.md](../SUPPORT.md). There is no paid support; answers
   come from the maintainers and other colleges when they can.
