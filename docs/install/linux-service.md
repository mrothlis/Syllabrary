# Install Syllabrary on a Linux server without Docker

Use this guide if your IT department runs Linux servers but doesn't allow
Docker. Syllabrary then runs as an ordinary Linux service: Python and the
gunicorn web server under systemd, with nginx in front for HTTPS. One script
does the install and later updates.

It works on **Ubuntu 22.04 or 24.04 LTS** and **Debian 12 or 13** (it needs
Python 3.10 or newer, which all of them include). The project tested every
step below on a fresh Ubuntu 24.04 server, including a restart and an update.

If Docker is allowed, the [Linux server with Docker](linux-docker.md) guide
is simpler to keep running (backups, restores and checks are built in).

## Contents

- [1. Before you start](#1-before-you-start)
- [2. Download Syllabrary](#2-download-syllabrary)
- [3. Run the installer](#3-run-the-installer)
- [4. Turn on HTTPS](#4-turn-on-https)
- [5. Create your administrator and set it up](#5-create-your-administrator-and-set-it-up)
- [6. Nightly schedule sync](#6-nightly-schedule-sync)
- [7. Backups](#7-backups)
- [7a. Security settings for this server](#7a-security-settings-for-this-server)
- [7b. Email alerts when something goes wrong](#7b-email-alerts-when-something-goes-wrong)
- [8. Updating](#8-updating)
- [9. Troubleshooting](#9-troubleshooting)
- [10. Removing it](#10-removing-it)

## 1. Before you start

Do Parts 0, 1 and 2 of the [Linux server with Docker](linux-docker.md) guide
first. They're the same here: what to ask IT for (leave out the Docker
download addresses), how to connect to the server, how to read the commands,
and preparing the server (updates, time zone, firewall).

Decide on the **database**:

- **local**: the installer puts PostgreSQL on this server. Simplest.
- **existing**: a database your IT department runs: PostgreSQL, Microsoft SQL
  Server or MySQL. Have its address ready, written as described in
  [Databases](databases.md), for example
  `postgres://LOGIN:PASSWORD@db.example.edu:5432/syllabrary`.

## 2. Download Syllabrary

```sh
sudo apt install -y git
cd /opt
sudo git clone https://github.com/mrothlis/syllabrary.git
cd /opt/syllabrary
```

**You should see** no errors; `ls` lists `manage.py`, `deploy` and `docs`.
(If it asks for a username and password, see the note in
[Part 3 of the Docker guide](linux-docker.md#part-3-download-syllabrary).)

## 3. Run the installer

```sh
sudo deploy/linux/syllabrary-service.sh install
```

It asks four questions (press Enter to accept a suggestion in `[brackets]`):

1. **Web address**, such as `syllabus.example.edu`.
2. **Database**: `local` or `existing` (then paste the address).
3. **HTTPS**: `automatic` gets a free Let's Encrypt certificate now (the
   address must be in public DNS pointing here, with ports 80 and 443 open
   to the internet). `later` skips it; see [step 4](#4-turn-on-https).
4. **Time zone**, as an IANA name such as `America/Chicago` or
   `Europe/London`. The suggestion is the server's own time zone.

It then installs Python, nginx and (for `local`) PostgreSQL; creates a
`syllabrary` system account; installs Syllabrary's Python packages into
`/opt/syllabrary/venv`; writes the settings file `/opt/syllabrary/.env` with
a random secret key; sets up the database and the starter template; and
starts the `syllabrary` service and nginx. This takes 3 to 10 minutes.

**You should see**, at the end:

```text
Syllabrary is running. Open https://syllabus.example.edu (or http://syllabus.example.edu until HTTPS is on).
Next: create your administrator login with:  sudo syllabrary-manage createsuperuser
```

Syllabrary now starts by itself whenever the server restarts.

## 4. Turn on HTTPS

Skip this if the installer said `HTTPS is on.`

- **Free Let's Encrypt certificate** (public servers): once DNS and the
  firewall are ready, run:

  ```sh
  sudo certbot --nginx -d syllabus.example.edu --redirect
  ```

  It renews itself automatically.
- **A certificate from your IT department**: save the certificate (with its
  intermediate certificates) as `/etc/ssl/certs/syllabrary.pem` and the
  private key as `/etc/ssl/private/syllabrary.key` (see
  [Part 5.1 of the Docker guide](linux-docker.md#51-only-for-own-certificate-copy-in-your-certificate-files)
  for how to paste or convert them). Then open the web server settings:

  ```sh
  sudo nano /etc/nginx/sites-available/syllabrary
  ```

  Below the line `server_name ...;` add these lines, with your address in
  the last one:

  ```nginx
      listen 443 ssl;
      ssl_certificate     /etc/ssl/certs/syllabrary.pem;
      ssl_certificate_key /etc/ssl/private/syllabrary.key;
      if ($scheme = http) { return 301 https://$host$request_uri; }
  ```

  Save (**Ctrl+O**, **Enter**, **Ctrl+X**), then check and reload:

  ```sh
  sudo nginx -t
  sudo systemctl reload nginx
  ```

  **You should see** `syntax is ok` and `test is successful`.

- **A load balancer or web server in front that handles HTTPS**:
  point it at this server's port 80. Then tell Syllabrary that visitors
  arrive over HTTPS. Open the web server settings:

  ```sh
  sudo nano /etc/nginx/sites-available/syllabrary
  ```

  Change the line `proxy_set_header X-Forwarded-Proto $scheme;` to
  `proxy_set_header X-Forwarded-Proto https;`, save, then run
  `sudo nginx -t` and `sudo systemctl reload nginx`. (Ask IT to allow port
  80 on this server only from the load balancer.)

Open `https://YOUR-ADDRESS/healthz`; **you should see** `ok`.

## 5. Create your administrator and set it up

```sh
sudo syllabrary-manage createsuperuser
```

Then follow **[Set up Syllabrary for your institution](set-up.md)**. On this
setup, wherever it says `python manage.py`, type `sudo syllabrary-manage`.
To change a setting:

```sh
sudo nano /opt/syllabrary/.env
sudo systemctl restart syllabrary
```

For [single sign-on](../single-sign-on.md) with Microsoft Entra ID or
another OpenID Connect provider, a guided command asks the few questions,
writes the settings and restarts for you:

```sh
sudo deploy/linux/syllabrary-service.sh sso
```

## 6. Nightly schedule sync

The installer adds a nightly sync (2:15 AM, server time) but leaves it off.
Once `sudo syllabrary-manage sync_sis` works by hand, turn it on. If you set
up an [instructor directory](../instructor-directory.md) or a
[department table](../departments.md), each sync reads them too, so they need
no timer of their own.

```sh
sudo systemctl enable --now syllabrary-sync.timer
```

To see when it runs and what it did:

```sh
systemctl list-timers syllabrary-sync.timer
journalctl -u syllabrary-sync -n 20
```

## 7. Backups

The installer schedules a backup every night at 1:30 AM (server time). It
saves the database (when it is the local one the installer set up), the
`.env` settings file and the `data` folder in one file in
`/opt/syllabrary/backups`, which only root can open, and keeps the newest
14. The same job then removes audit events older than
`AUDIT_RETENTION_DAYS`, if you set one.

Make one now to check it works:

```sh
cd /opt/syllabrary
sudo deploy/linux/syllabrary-service.sh backup
```

**You should see** `Backup saved: /opt/syllabrary/backups/syllabrary-DATE.tar.gz`.

**Encrypt your backups.** They hold faculty information and keys. A new
install does this for you: the script makes `/opt/syllabrary/backup-passphrase`
and adds `BACKUP_PASSPHRASE_FILE` to `.env`. Show the passphrase with
`sudo cat /opt/syllabrary/backup-passphrase` and save it somewhere safe off
this server (your institution's password manager); without it, backups can't
be restored. On an install from an older version, `backup` warns that the
backup is not encrypted; make a passphrase file, save its contents somewhere
safe, and tell Syllabrary to use it:

```sh
sudo sh -c 'openssl rand -base64 48 > /opt/syllabrary/backup-passphrase && chmod 600 /opt/syllabrary/backup-passphrase'
sudo cat /opt/syllabrary/backup-passphrase
echo 'BACKUP_PASSPHRASE_FILE=/opt/syllabrary/backup-passphrase' | sudo tee -a /opt/syllabrary/.env
```

From then on backups end in `.tar.gz.enc` (AES-256). Without the passphrase
they can never be restored.

**With an existing database** (one IT runs), the backup holds only `.env`
and `data`: your database team's backups cover the data. Ask them to
include the Syllabrary database and to encrypt its backups. Syllabrary can't
see their backups, so either ask them to run
`sudo syllabrary-manage record_backup` after each one, or add
`BACKUP_MAX_AGE_HOURS=0` to `.env` so the health check doesn't expect any
([Backups Syllabrary can see](../site-health.md#backups-syllabrary-can-see)).

**Copy backups off this server.** Losing the server must not lose the
backups. Set `BACKUP_OFFSITE_DEST` in `.env` to a mounted folder (another
disk, an SMB/NFS share) or an [rclone](https://rclone.org) remote for cloud
storage, and every backup copies itself there as it is made; the Site check
page and health alerts say when a copy fails. Or ask IT to include
`/opt/syllabrary/backups` in the server's regular backups.

**Prove the backups restore.** On an install whose database is the local
PostgreSQL, a monthly timer restores the newest backup into a scratch
database and checks it (the real database is never touched); a failed test
is emailed. Run it by hand any time:

```sh
sudo deploy/linux/syllabrary-service.sh verify-backup
```

(On installs made before this feature, one `sudo deploy/linux/syllabrary-service.sh update`
sets up the timer. A database run elsewhere is restore-tested with its own
team's tools; they can run `sudo syllabrary-manage record_backup --verified`
afterwards so the Site check page knows.)

To restore a backup for real (this replaces the current data, after making a
safety backup):

```sh
cd /opt/syllabrary
sudo deploy/linux/syllabrary-service.sh restore backups/syllabrary-DATE.tar.gz
```

Type `yes` when asked. **You should see** `Database restored.` and then
`Syllabrary restarted.`

That puts back the database only. To also put back the `data` folder (theme,
schedule files) and see the settings that were saved with the backup, add
`--with-files`:

```sh
sudo deploy/linux/syllabrary-service.sh restore backups/syllabrary-DATE.tar.gz --with-files
```

The files from the backup replace the ones in `data` with the same names.
Your current `.env` is never overwritten: the saved settings go into a new
file, `/opt/syllabrary/.env.from-backup`. Compare the two with
`sudo diff /opt/syllabrary/.env /opt/syllabrary/.env.from-backup`, copy over
any line you need (for example `DJANGO_SECRET_KEY` when moving to a new
server), then run `sudo systemctl restart syllabrary`.

Each backup records which Syllabrary version made it. If that is not the
version this server runs, the restore says so before it starts. A backup from
an older version is fine: the restore updates it. For a backup from a newer
version, switch the server to that version first (see "Going back to an
earlier version" below, using the newer version's name).

> Restored a backup with an earlier copy of this script and now see
> "permission denied" errors? Earlier copies restored the tables as the
> `postgres` administrator, so Syllabrary couldn't use them. Update (step 8),
> then restore the same backup again: the new script restores them as
> Syllabrary's own database login.

> Installed before December 2026? You may have a backup line in
> `/etc/cron.d/syllabrary-backup` from an older version of this guide. Run
> `sudo rm /etc/cron.d/syllabrary-backup` and then
> `sudo deploy/linux/syllabrary-service.sh update`, which sets up the new
> nightly backup.

## 7a. Security settings for this server

The installer already:

- runs Syllabrary as its own `syllabrary` account with no login and no
  administrator rights, under systemd's sandboxing (it can write only to
  `/opt/syllabrary/data`, can't see other users' files, and can't gain
  privileges);
- makes `.env` readable only by root and that account;
- installs the exact, checksum-verified package versions in
  `requirements-lock.txt`;
- stops nginx advertising its version. The security headers (Content
  Security Policy and the rest) come from Syllabrary itself.

Once HTTPS works (step 4), add HSTS so browsers refuse plain HTTP, then restart:

```sh
echo 'DJANGO_HSTS_SECONDS=3600' | sudo tee -a /opt/syllabrary/.env
sudo systemctl restart syllabrary
```

After a week without problems, change `3600` to `31536000` (one year) in
`.env` and restart again.

Ask IT for:

- **Operating system updates:** automatic security updates
  (`sudo apt install unattended-upgrades`), or the server in their normal
  patching.
- **Logs:** Syllabrary's log, including the audit trail of who did what,
  goes to the system journal (`journalctl -u syllabrary`). Ask IT to forward
  it with their log agent. For a log system that reads JSON, add
  `LOG_FORMAT=json` to `.env` and restart.

## 7b. Email alerts when something goes wrong

The installer also adds an **hourly health check** (`syllabrary-health.timer`).
It emails your administrators when a sync or backup fails, the HTTPS
certificate is about to expire, a database update is waiting, or someone
changed the audit trail. Installed before this version? Run
`sudo deploy/linux/syllabrary-service.sh update` to add it.

It needs email. Ask IT for your institution's mail relay's name and port, permission
for this server to send through it, and an approved sender address (the
request to copy is in [Set up email](../site-health.md#set-up-email)). Then
add their answers to `/opt/syllabrary/.env`:

```sh
sudo nano /opt/syllabrary/.env
```

```
EMAIL_HOST=smtp-relay.example.edu
EMAIL_PORT=25
DEFAULT_FROM_EMAIL=Syllabus Library <syllabus-noreply@example.edu>
ALERT_EMAILS=webadmin@example.edu
SYLLABRARY_SITE_URL=https://syllabus.example.edu
```

(With a relay that needs a login, usually port 587, also add
`EMAIL_USE_TLS=true`, `EMAIL_HOST_USER=...` and `EMAIL_HOST_PASSWORD=...`.)
Save with Ctrl+O, Enter, Ctrl+X, then restart and send a test email:

```sh
sudo systemctl restart syllabrary
sudo syllabrary-manage send_test_email you@example.edu
```

**You should see** `Sent to you@example.edu`. To see the health check's
last runs: `journalctl -u syllabrary-health -n 20`.

Then open **Site check** in Syllabrary's top menu and fix anything red
([Site check, email and health alerts](../site-health.md)).

## 8. Updating

If you keep a test copy (see [Running Syllabrary](../operations.md)),
update it first, check it for a day, then update production the same way.

```sh
cd /opt/syllabrary
sudo deploy/linux/syllabrary-service.sh update
```

It backs up first (and stops, changing nothing, if the backup fails),
switches to the newest **released** version (the newest version tag, such as
`v1.2.0`), shows what changed from the [changelog](../../CHANGELOG.md),
updates the Python packages (to the exact, checked versions in
`requirements-lock.txt`) and the database, restarts, and runs the **smoke
test** (the site's main pages, database updates and security headers). If
any step fails, it **rolls back by itself**: it puts back the old version
and the database from the backup it just made, and checks the site again.
**You should see** `Updated from OLD to NEW, and every check passed.`

If your database is run elsewhere (not on this server), the update can't
back it up: make sure it has a backup first. A failed update then puts back
the code automatically, but not the database.

If no version has been released yet, it says so and follows the newest code
on the main branch instead.

To install one particular version, name it:

```sh
sudo deploy/linux/syllabrary-service.sh update --to v1.2.0
```

Security fixes to Syllabrary and its Python packages arrive as new versions:
watch the repository on GitHub for releases and security advisories
(**Watch**, **Custom**, **Releases** and **Security alerts**). The operating
system and Python itself are patched by Ubuntu or Debian: keep
`unattended-upgrades` on (it is on by default) and reboot when
`/var/run/reboot-required` exists. See
[Running Syllabrary](../operations.md#keeping-it-patched).

### Going back to an earlier version

If you find a problem after an update that passed its checks, undo it:

```sh
cd /opt/syllabrary
sudo deploy/linux/syllabrary-service.sh rollback
```

It puts back the version you had before the last update and (with a local
database) the database from the backup made just before it, after making a
safety backup of the current data. Anything changed on the site since the
update is lost from the site. Type `yes` to go ahead.

To go back further than the last update, do it by hand:

1. Find the backup made before that update (the newest file from that
   time). Write its name down now, because step 2 makes another one:

   ```sh
   ls -lt /opt/syllabrary/backups | head
   ```

2. Go back to the old version (replace `v1.1.0` with its name). It warns that
   this is an older version: type `yes`.

   ```sh
   sudo deploy/linux/syllabrary-service.sh update --to v1.1.0
   ```

3. Restore the backup from step 1:

   ```sh
   sudo deploy/linux/syllabrary-service.sh restore backups/syllabrary-DATE.tar.gz
   ```

4. Check that Syllabrary works: `sudo deploy/linux/syllabrary-service.sh smoke-test`.

## 9. Troubleshooting

| Problem | What to do |
|---|---|
| Anything | First: `sudo deploy/linux/syllabrary-service.sh status`. It shows whether the service and nginx run and whether Syllabrary answers. |
| See Syllabrary's log | `journalctl -u syllabrary -n 50` |
| "502 Bad Gateway" | Syllabrary isn't running. Check its log (above), fix what it says (often the database address in `.env`), then `sudo systemctl restart syllabrary`. |
| "Bad Request (400)" | The address you typed isn't in `DJANGO_ALLOWED_HOSTS` in `.env`. Add it, then restart. |
| "CSRF verification failed" when signing in | HTTPS isn't on yet, or you used `http://`. Finish [step 4](#4-turn-on-https). |
| certbot fails | Let's Encrypt must reach this server on ports 80 and 443 at its public address. On a server reachable only on your internal network, use a certificate from IT instead. |
| `nginx: [emerg] ... Address already in use` | Another web server (often Apache) uses port 80: `sudo systemctl disable --now apache2`, then `sudo systemctl restart nginx`. |
| `healthz` says `database unavailable` | See [Checking the connection](databases.md#checking-the-connection). |
| Signing in, sync and disk problems | The same as [the Docker guide's troubleshooting](linux-docker.md#signing-in), using `sudo syllabrary-manage` for commands. |
| Asking for help | `sudo deploy/linux/syllabrary-service.sh support-bundle` collects versions, service state, recent logs and health results, with every secret removed, into one file to attach to a [GitHub issue](https://github.com/mrothlis/syllabrary/issues). Logs can still mention names, so look inside first. |

## 10. Removing it

```sh
cd /opt/syllabrary
sudo deploy/linux/syllabrary-service.sh uninstall
```

Type `DELETE` when asked. It removes the service and the web server
settings, then tells you what's left to delete by hand (the folder, and a
local database if you used one).
