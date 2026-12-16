# Site check, email and health alerts

Syllabrary can watch itself and tell you when something goes wrong, so you
don't find out from a faculty member a week later.

- The **Site check** page (menu: **Site check**, address `/manage/site-check/`)
  shows green, yellow or red for each setting and job, checked when you open
  it. Every item links to its part of this page.
- The **health alerts** job (`python manage.py check_health`) runs every hour.
  When a schedule sync fails, a backup is missed, the HTTPS certificate is
  about to expire, a database update is waiting, or someone changed the audit
  trail directly in the database, it emails your administrators.

Health alerts need **email**: the one-time setup with your IT department is
below. Without email, problems still show on the Site check page and in the
server log, but nobody is told.

## Contents

- [Set up email](#set-up-email)
- [Health alerts](#health-alerts)
- [Schedule the health alerts job](#schedule-the-health-alerts-job)
- [Backups Syllabrary can see](#backups-syllabrary-can-see)
- [Each check on the Site check page](#each-check-on-the-site-check-page)
- [Settings](#settings)

## Set up email

A one-time request to your IT department.

Syllabrary sends email through your institution **mail relay** (an SMTP server).
It never sends email directly to the internet.

### 1. What to ask your IT department for

Copy this to your IT department or email team:

> Syllabrary, our syllabus site on server **[server name or address]**, needs
> to send a small number of automatic emails (alerts to its administrators,
> fewer than 50 a day). Please:
>
> 1. Tell us the **mail relay** to use: its name (for example
>    `smtp-relay.example.edu`) and **port** (usually 25, or 587 with a login).
> 2. **Allow this server to send through it**. If the relay needs a login,
>    give us a username and password for a service account.
> 3. Approve a **sender address**, such as `syllabus-noreply@example.edu`,
>    and make sure messages from it pass SPF/DKIM so they don't land in spam.

On **Azure, AWS and Google Cloud**, outgoing port 25 is usually blocked. Ask
for a relay that accepts port **587 with a login** (your mail relay,
Microsoft 365 or Google Workspace SMTP relay, Amazon SES, or similar).

### 2. Add the settings

Add these to Syllabrary's settings (the `.env` file on a server, or the
environment variables of your cloud service), using what IT gave you, then
restart Syllabrary. See [Changing a setting](install/set-up.md#running-a-command-on-your-setup).

Relay on port 25 with no login (common on institutional networks):

```
EMAIL_HOST=smtp-relay.example.edu
EMAIL_PORT=25
DEFAULT_FROM_EMAIL=Syllabus Library <syllabus-noreply@example.edu>
ALERT_EMAILS=webadmin@example.edu
SYLLABRARY_SITE_URL=https://syllabus.example.edu
```

Relay on port 587 with a login:

```
EMAIL_HOST=smtp.example.edu
EMAIL_PORT=587
EMAIL_USE_TLS=true
EMAIL_HOST_USER=svc-syllabus
EMAIL_HOST_PASSWORD=the-password-IT-gave-you
DEFAULT_FROM_EMAIL=Syllabus Library <syllabus-noreply@example.edu>
ALERT_EMAILS=webadmin@example.edu,registrar-it@example.edu
SYLLABRARY_SITE_URL=https://syllabus.example.edu
```

- `ALERT_EMAILS` is who gets alerts, separated by commas. A shared mailbox or
  a team list is best, so alerts still arrive when someone is away. Leave it
  out and every active superuser with an email address gets them.
- `SYLLABRARY_SITE_URL` is your site's address. Alerts use it for links, and
  the certificate check uses it.

### 3. Send a test email

Open **Site check**, find **Email**, and press **Send a test email to (your
address)**. Your own account needs an email address (Admin, Users).

Or run this command ([how to run a command on your setup](install/set-up.md#running-a-command-on-your-setup)):

```
python manage.py send_test_email you@example.edu
```

**You should see** `Sent to you@example.edu`, and the email should arrive
within a few minutes. If it doesn't:

| What you see | What to do |
|---|---|
| `Email isn't set up` | `EMAIL_HOST` is empty. Add it and restart. |
| `didn't accept the email` and `Connection refused` or `timed out` in the log | The server can't reach the relay. Ask IT to allow this server, or check the port. |
| `Relay access denied` or `authentication` in the log | The relay doesn't trust this server yet, or the login is wrong. Send IT the log line. |
| `Sent`, but nothing arrives | Check spam. Ask IT to check the relay's log for the sender address. |

## Health alerts

`check_health` looks at these, every hour:

| Problem | Alerted when |
|---|---|
| [Schedule sync](#check-sync) | The last automatic sync failed or never finished, or one is overdue (needs `SIS_SYNC_TIME`, or two syncs a day apart). |
| [Backups](#check-backups) | The last backup Syllabrary heard about failed, or is older than `BACKUP_MAX_AGE_HOURS` (26 hours). |
| [Offsite backup copies](#check-offsite) | Copying a backup to `BACKUP_OFFSITE_DEST` failed, or no copy has arrived lately. |
| [Backup restore test](#check-restore-test) | The monthly `verify-backup` restore test failed or is overdue. |
| [Single sign-on](#check-sso) | The SSO client secret or certificate (`SSO_SECRET_EXPIRES`) expires within 30 days, or already has. |
| [HTTPS certificate](#check-certificate) | It expires within `CERT_WARN_DAYS` (21 days), or browsers would reject it. |
| [Database updates](#check-migrations) | A database update (migration) hasn't been applied. |
| [Audit trail](#check-audit) | Once a day it verifies the audit trail's hash chain; alerted if an event was changed or removed in the database. |

How the emails work:

- A new problem is emailed at once, in one email with any others.
- While it lasts, it is emailed again every `ALERT_REPEAT_HOURS` (24 hours),
  not every hour.
- When it is fixed, one last email says so.
- If email isn't working, the alert is tried again at the next run.
- **Admin, Logs, Health alerts** lists every alert, when it started, and when
  it was last emailed. Each email sent is also in the audit trail as
  `health.alert_sent`.

## Schedule the health alerts job

Run `python manage.py check_health` **every hour**. Most install paths do it
for you:

| Your setup | What to do |
|---|---|
| Linux with Docker | `sudo ./syllabrary.sh schedule-jobs` adds it (run it again if you scheduled jobs before this version). See [Part 14](install/linux-docker.md#part-14-schedule-nightly-backups-and-syncs). |
| Linux without Docker | The installer adds the `syllabrary-health.timer`; `sudo deploy/linux/syllabrary-service.sh update` adds it to older installs. |
| Windows Server | Add a scheduled task: [Windows guide, step 7](install/windows-iis.md#7-nightly-schedule-sync). |
| Azure | Add a scheduled job: [Azure guide, step 8](install/azure.md#8-nightly-schedule-sync). |
| AWS | Add a schedule: [AWS guide, step 10](install/aws.md#10-nightly-schedule-sync). |
| Google Cloud | Add a Cloud Scheduler job: [Google Cloud guide, step 8](install/google-cloud.md#8-nightly-schedule-sync). |
| Kubernetes or another platform | A CronJob with schedule `5 * * * *` running `python manage.py check_health`. |

To run it by hand and see what it finds without emailing anyone:

```
python manage.py check_health --no-email
```

**You should see** `OK: no problems found.`, or one `PROBLEM:` line for each
problem. Add `--verify-audit` to check the audit trail now instead of once a
day.

## Backups Syllabrary can see

Syllabrary can't look inside your backup system, so each backup tells it when
it finishes, by running `python manage.py record_backup`.

- **Linux with Docker** (`syllabrary.sh backup`) and **Linux without Docker**
  (the nightly backup timer, when the database is on the same server) do this
  for you.
- **Another tool makes the backups** (your database team's SQL Server job, a
  backup agent): have it run `python manage.py record_backup --note "nightly"`
  after each backup, or `record_backup --failed` when one fails.
- **A cloud database backs itself up** (Azure Database, Amazon RDS, Cloud
  SQL): set `BACKUP_MAX_AGE_HOURS=0`. The Site check page then says backups
  aren't checked by Syllabrary, and nobody is alerted.

Until a backup has been recorded, the Site check page shows Backups in yellow
but doesn't send alerts, so a new install isn't flooded with emails.

## Each check on the Site check page

Only staff (administrators) can open the page. It never shows passwords or
keys.

<a id="check-version"></a>
### Version and environment

Which release of Syllabrary is running (and, for a published release image,
the commit and date it was built from), and whether this copy is the
production site or a test or development copy (`SYLLABRARY_ENVIRONMENT`).
Always green: it is there so you can see at a glance what is running. On a
test or development copy, every page also shows a banner saying so. See
[Running Syllabrary: environments, updates and patches](operations.md).

<a id="check-debug"></a>
### Debug mode

Red when `DJANGO_DEBUG=true`. Debug mode shows settings and code on error
pages, so it must be off on any server other people can reach. Remove the
line or set `DJANGO_DEBUG=false`, then restart. A test copy on your own
computer can leave it on.

<a id="check-secret-key"></a>
### Secret key

Red when `DJANGO_SECRET_KEY` is missing, the development value, or shorter
than 32 characters (Syllabrary refuses to start that way with debug off).
Make a new one with
`python -c "import secrets; print(secrets.token_urlsafe(50))"`. Changing it
signs everyone out.

<a id="check-allowed-hosts"></a>
### Allowed web addresses

Red when `DJANGO_ALLOWED_HOSTS` contains `*`; yellow when it lists only
`localhost`. Set it to your site's address, such as
`DJANGO_ALLOWED_HOSTS=syllabus.example.edu`.

<a id="check-https"></a>
### HTTPS

Green when the page came over HTTPS and sign-in cookies are HTTPS-only.
Yellow on plain HTTP on your own computer. Red on plain HTTP anywhere else:
turn on HTTPS with your install guide's HTTPS step. If HTTPS ends at a proxy
or load balancer in front of Syllabrary, set `DJANGO_BEHIND_HTTPS_PROXY=true`
so Syllabrary knows.

<a id="check-hsts"></a>
### HSTS (always use HTTPS)

Yellow while `DJANGO_HSTS_SECONDS` is `0`. Once HTTPS works, set it to
`3600`; after a week with no problems, `31536000` (a year). See
[HSTS](glossary.md#hsts).

<a id="check-certificate"></a>
### HTTPS certificate

Syllabrary connects to its own address (`SYLLABRARY_SITE_URL`, or the first
name in `DJANGO_ALLOWED_HOSTS`) and reads the certificate's expiry date.
Yellow within `CERT_WARN_DAYS` days (21) of expiry, red within 7 days or when
browsers would reject it. Automatic certificates (Caddy, certbot, cloud
platforms) renew themselves about 30 days before expiry, so a warning usually
means renewal stopped: check the logs of whatever renews it. A certificate
from your institution needs renewing by hand.

Gray ("Not used") when Syllabrary doesn't know its address, or can't reach it
from the server (common when the server can't see its own public address).
`CERT_WARN_DAYS=0` turns the check off.

<a id="check-sso"></a>
### Single sign-on

Green when [single sign-on](single-sign-on.md) is on; gray when people sign
in with Syllabrary passwords. When `SSO_SECRET_EXPIRES` is set (the date the
OIDC client secret or SAML certificate expires; `syllabrary.sh sso` asks for
it), the check turns yellow 30 days ahead and red once the date passes, and
administrators are emailed — so SSO sign-in never breaks by surprise when an
Entra ID client secret quietly runs out.

<a id="check-sync"></a>
### Schedule sync

Red when the last automatic sync failed or never finished, yellow when one is
overdue or none has run, gray when the schedule is uploaded by hand. The
**Schedule sync** page has the details: what went wrong and what changed
([Schedule sync page](admin-reference.md#schedule-sync-page)). Set
`SIS_SYNC_TIME` to the time your sync runs so late syncs are noticed. Gray,
"paused", when automatic sync is turned off on the
[Connections page](connections.md).

<a id="check-departments"></a>
### Departments

Yellow when subjects in the current schedule have no department (no chair sees
those sections, and they get no department or college shared text), or when
the department table couldn't be read. Gray when no departments are used.
Open the [Departments page](departments.md) to place them, or see what went
wrong with the table. Not part of the emailed health alerts.

<a id="check-email"></a>
### Email

Yellow when `EMAIL_HOST` is empty, `DEFAULT_FROM_EMAIL` isn't set, or nobody
would get alerts. See [Set up email](#set-up-email). The **Send a test
email** button checks the whole path.

<a id="check-health-job"></a>
### Health alerts job

Yellow when `check_health` has never run, or not in the last 3 hours. See
[Schedule the health alerts job](#schedule-the-health-alerts-job).

<a id="check-updates"></a>
### Updates

What the weekly update job (`syllabrary.sh update --auto`, set up by
`schedule-jobs` on Linux with Docker) last found and did, and how it is set
(`AUTO_UPDATES`). Green when the last run installed something or found
nothing to do. Yellow when a newer release is waiting for a person (a new
major version, a release with steps to do by hand, or a feature release your
setting doesn't take), when an update didn't pass its checks and was undone
by itself (nothing is lost; please report it), or when the job hasn't run for
over nine days. Red when the job itself failed: run
`sudo ./syllabrary.sh check` on the server. Gray when no update job reports
in (other install types are updated by hand each term; see
[Automatic updates](operations.md#automatic-updates)). The job emails
administrators each time it installs something, holds a release back, or
fails.

<a id="check-backups"></a>
### Backups

Green when a backup was recorded within `BACKUP_MAX_AGE_HOURS` (26); red when
the last one is older or failed; yellow when none was ever recorded; gray
when the check is off. See [Backups Syllabrary can see](#backups-syllabrary-can-see).

<a id="check-offsite"></a>
### Offsite backup copies

Backups in the server's own `backups/` folder are lost with the server. With
`BACKUP_OFFSITE_DEST` set (a mounted folder or an rclone remote), each backup
is copied there as it is made: green when the newest copy is fresh, red when
a copy failed or stopped arriving, and administrators are emailed. Gray when
the setting is unset — then this check is the reminder to set it.

<a id="check-restore-test"></a>
### Backup restore test

A backup nobody has ever restored is a hope, not a backup. `syllabrary.sh
verify-backup` (on the Linux service: `syllabrary-service.sh verify-backup`)
restores the newest backup into a scratch database and checks what came out —
the real database is never touched. `schedule-jobs` runs it monthly (the
Linux service installs a monthly timer). Where the database is run elsewhere,
its own team's restore drills can run `manage.py record_backup --verified`
to report here. Green when the last test passed recently; red (and emailed) when it
failed — until that is fixed, assume the backups cannot be restored; yellow
when it has never run or is overdue.

<a id="check-audit"></a>
### Audit trail

The audit trail records who did what, and each event is chained to the one
before it with a hash. Green when the last check (once a day, by
`check_health`, or `python manage.py verify_audit_log`) found the chain
intact. Red when an event was changed or removed directly in the database:
tell your security office, and see [Logs and the audit trail](security.md#logs-and-the-audit-trail).

<a id="check-time-zone"></a>
### Time zone

Yellow when `TIME_ZONE` isn't set, so Syllabrary uses UTC. Set it to your
institution's time zone name, such as `America/Chicago`, `Europe/London` or
`Australia/Sydney`. The check also shows the time Syllabrary thinks it is;
if that's wrong, ask IT to check the server's clock.

<a id="check-migrations"></a>
### Database is up to date

Red when a database update (migration) from a new version hasn't been
applied, so some pages may fail. Docker and cloud installs apply them when
they start; otherwise run `python manage.py migrate`.

<a id="check-database"></a>
### Database

Yellow on SQLite, which is fine for trials and test copies but not for the
real site. See [Databases](install/databases.md).

<a id="check-shared-text"></a>
### Shared text on published syllabi

Yellow when shared or template text changed on more published syllabi than
could be updated at once. Run `python manage.py republish_shared_text`. See
[Templates and shared sections](templates.md).

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `EMAIL_HOST` | none | Your mail relay. Empty: no email. |
| `EMAIL_PORT` | `25` | The relay's port. |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | none | Only if the relay needs a login. |
| `EMAIL_USE_TLS` | `false` | `true` for STARTTLS, usually port 587. |
| `EMAIL_USE_SSL` | `false` | `true` for implicit TLS, usually port 465. Never both. |
| `EMAIL_TIMEOUT` | `20` | Seconds to wait for the relay. |
| `EMAIL_BACKEND` | SMTP | Leave alone. `django.core.mail.backends.console.EmailBackend` prints emails to the log instead, for a test copy. |
| `DEFAULT_FROM_EMAIL` | none | The sender address IT approved. |
| `ALERT_EMAILS` | superusers | Who gets health alerts, comma-separated. |
| `ALERT_REPEAT_HOURS` | `24` | How often a problem that lasts is emailed again. |
| `SYLLABRARY_SITE_URL` | first allowed host | Your site's address, for links and the certificate check. |
| `BACKUP_MAX_AGE_HOURS` | `26` | Alert when the last backup is older than this. `0` turns the check off. |
| `CERT_WARN_DAYS` | `21` | Alert this many days before the certificate expires. `0` turns the check off. |
| `SYLLABRARY_DOCS_URL` | this documentation site | Where the Site check page's help links go, if you keep your own copy of these docs. |

Email is only used for health alerts and the test email today. Everything
that sends email uses the same settings, so features added later need no new
setup.
