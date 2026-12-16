# Install Syllabrary on Windows Server with IIS

Use this guide if your IT department runs Windows Server and IIS. Syllabrary
runs as a normal IIS website: IIS handles HTTPS and starts Syllabrary
(Python with the waitress web server) through Microsoft's
**HttpPlatformHandler** module. One PowerShell script does the install and
later updates.

> **Testing status.** The project's automated tests follow this guide on
> fresh **Windows Server 2022 and 2025** machines every week and whenever the
> Windows files change: steps 2 to 4 (IIS, HttpPlatformHandler, Python from
> python.org, the installer, with SQL Server Express and with SQLite), the
> checks in step 6, an update (step 9) and removal (step 11). Those tests
> can't cover the HTTPS certificate and binding (step 5), URL Rewrite, the
> nightly tasks (step 7), or your own network and database server, so try
> it on a test server first and report what happens on the project's
> GitHub page.

Works on **Windows Server 2019, 2022 or 2025**. The usual database is
Microsoft SQL Server; PostgreSQL and MySQL for Windows also work
([Databases](databases.md)).

## Contents

- [1. What to ask IT for](#1-what-to-ask-it-for)
- [2. Prepare the server](#2-prepare-the-server)
- [3. Download Syllabrary](#3-download-syllabrary)
- [4. Run the installer](#4-run-the-installer)
- [5. Turn on HTTPS](#5-turn-on-https)
- [6. Create your administrator and set it up](#6-create-your-administrator-and-set-it-up)
- [7. Nightly schedule sync](#7-nightly-schedule-sync)
- [8. Backups](#8-backups)
- [8a. Security settings for this server](#8a-security-settings-for-this-server)
- [8b. Email alerts](#8b-email-alerts)
- [9. Updating](#9-updating)
- [10. Troubleshooting](#10-troubleshooting)
- [11. Removing it](#11-removing-it)

## 1. What to ask IT for

> **Request: a server for Syllabrary (syllabus library)**
>
> 1. A **Windows Server 2022** (or 2019/2025) virtual machine with 2 CPU
>    cores, 4 GB of memory and 40 GB of disk, and an administrator login I
>    can use over Remote Desktop.
> 2. An **empty SQL Server database** named `syllabrary` and a SQL login that
>    owns it (see [Databases](databases.md#what-to-ask-your-database-team-for)).
> 3. **Outbound internet access** from the server to `python.org`,
>    `pypi.org`, `files.pythonhosted.org`, `github.com` and
>    `download.microsoft.com`, to install and update the software.
> 4. A **web address** such as `syllabus.example.edu` pointing at the
>    server, with ports **80 and 443** open to everyone who should see the
>    library.
> 5. An **HTTPS certificate** for that address, installed in the server's
>    certificate store (or as a `.pfx` file with its password).
>
> 6. **Email for alerts**: your institution's mail relay's name and port (SMTP),
>    permission for this server to send through it, and an approved sender
>    address such as `syllabus-noreply@example.edu`.

Plus your institution's software, security, accessibility and contract
reviews.

## 2. Prepare the server

Connect with **Remote Desktop**. Every command below goes in **PowerShell
as administrator**: open **Start**, type `PowerShell`, right-click **Windows
PowerShell** and choose **Run as administrator**. Paste a command with
right-click, then press **Enter**.

### 2.1 Turn on IIS

```powershell
Install-WindowsFeature -Name Web-Server -IncludeManagementTools
```

**You should see** `Success: True`. (If it says a restart is needed, restart,
then open PowerShell as administrator again.)

### 2.2 Install HttpPlatformHandler

Microsoft's **HttpPlatformHandler v1.2** (64-bit) lets IIS start Python.
Download and install it with these two commands (the link is Microsoft's own
permanent link to `httpPlatformHandler_amd64.msi`):

```powershell
Invoke-WebRequest -UseBasicParsing 'https://go.microsoft.com/fwlink/?LinkId=690721' -OutFile "$env:TEMP\httpPlatformHandler.msi"
Start-Process msiexec.exe -Wait -ArgumentList '/i', "$env:TEMP\httpPlatformHandler.msi", '/quiet', '/norestart'
```

(Or download it from
[Microsoft's HttpPlatformHandler page](https://www.iis.net/downloads/microsoft/httpplatformhandler)
and run it with the suggested options.) Then check:

```powershell
Import-Module WebAdministration
Get-WebGlobalModule | Where-Object Name -eq 'httpPlatformHandler'
```

**You should see** one line naming `httpPlatformHandler`.

### 2.3 Install Python

Use **Python 3.14** (3.10 or newer works; the project's tests use 3.14 and
3.15). Go to [python.org's Windows downloads](https://www.python.org/downloads/windows/),
find the newest **Python 3.14** release, and download its **Windows
installer (64-bit)**, a file named like `python-3.14.11-amd64.exe`. (The
page also offers the new "Python install manager"; you don't need it for a
server.)

In the installer, tick **Add python.exe to PATH**, choose **Customize
installation**, keep the defaults on the next page, then on **Advanced
Options** tick **Install Python 3.14 for all users** and **Install**.
Installing for all users matters: the website runs as its own account,
which can't use a Python installed only for you.

Close PowerShell, open it again as administrator, and check:

```powershell
py -3 --version
```

**You should see** `Python 3.14.x`. If it shows a different version because
the server has several, the installer uses that one; that's fine if it's
3.10 or newer.

### 2.4 Install Git (optional)

Git makes updating one command. Install it from
[Git for Windows](https://git-scm.com/download/win) with the suggested
options, then close and reopen PowerShell. Without Git, you can download
Syllabrary as a ZIP file instead (step 3).

## 3. Download Syllabrary

With Git:

```powershell
cd C:\
git clone https://github.com/mrothlis/syllabrary.git C:\Syllabrary
cd C:\Syllabrary
```

Without Git: on the project's GitHub page choose **Code**, then **Download
ZIP**, and unzip it so that the files are in `C:\Syllabrary` (you should
have `C:\Syllabrary\manage.py`, not `C:\Syllabrary\syllabrary-main\manage.py`).
Then:

```powershell
cd C:\Syllabrary
Get-ChildItem -Recurse | Unblock-File
```

## 4. Run the installer

```powershell
cd C:\Syllabrary
powershell -ExecutionPolicy Bypass -File .\deploy\windows\install.ps1
```

It asks three questions:

1. **Web address**, such as `syllabus.example.edu`.
2. **Database address**, for SQL Server written like
   `mssql://LOGIN:PASSWORD@SQLSERVER-NAME:1433/syllabrary`
   (see [Databases](databases.md) for symbols in passwords and encryption
   options).
3. **Time zone**, as an IANA name such as `America/Chicago`, `Europe/London`
   or `Asia/Singapore`. Press Enter to accept the suggested `UTC`.

It then creates a Python environment in `C:\Syllabrary\venv`, installs
Syllabrary and the database driver, writes the settings file
`C:\Syllabrary\.env` with a random secret key, sets up the database and the
starter template, and creates an IIS application pool and website named
**Syllabrary** on port 80 (stopping the **Default Web Site** if it uses
port 80). This takes 3 to 10 minutes.

> **Installing without questions** (for example from a deployment tool):
> give the three answers on the command line instead.
>
> ```powershell
> powershell -ExecutionPolicy Bypass -File .\deploy\windows\install.ps1 -HostName syllabus.example.edu -DatabaseUrl 'mssql://LOGIN:PASSWORD@SQLSERVER-NAME:1433/syllabrary' -TimeZone America/New_York
> ```

**You should see**, at the end:

```text
Syllabrary is running in IIS for syllabus.example.edu.
```

## 5. Turn on HTTPS

1. **Import the certificate** if IT gave you a `.pfx` file (skip if it's
   already in the server's certificate store):

   ```powershell
   $pw = Read-Host -AsSecureString 'Certificate password'
   Import-PfxCertificate -FilePath C:\PATH\TO\certificate.pfx -CertStoreLocation Cert:\LocalMachine\My -Password $pw
   ```

2. **Add the HTTPS binding.** Open **IIS Manager** (Start, type `IIS`),
   expand the server, then **Sites**, select **Syllabrary**, and choose
   **Bindings…** on the right. Choose **Add…**: Type **https**, Port
   **443**, Host name your web address, tick **Require Server Name
   Indication**, and pick your certificate under **SSL certificate**.
   **OK**, then **Close**.
3. **Send http:// visitors to https://.** Install
   [IIS URL Rewrite](https://www.iis.net/downloads/microsoft/url-rewrite)
   (64-bit, suggested options), then run the installer again (step 4). It
   sees URL Rewrite and adds the redirect to `C:\Syllabrary\web.config`.

Open `https://YOUR-ADDRESS/healthz`; **you should see** `ok`.

> **A load balancer in front that handles HTTPS?** Skip steps 1 to 3
> and point the load balancer at this server's port 80. Syllabrary already
> treats every visit as HTTPS (`--url-scheme=https` in `web.config`). Ask IT
> to allow port 80 on this server only from the load balancer.

> No certificate from IT? [win-acme](https://www.win-acme.com/) gets a free
> Let's Encrypt certificate for an IIS site, if the server is reachable from
> the internet on port 80.

## 6. Create your administrator and set it up

```powershell
C:\Syllabrary\deploy\windows\manage.cmd createsuperuser
```

Then follow **[Set up Syllabrary for your institution](set-up.md)**. On this
setup, wherever it says `python manage.py`, type
`C:\Syllabrary\deploy\windows\manage.cmd`.

To change a setting, edit the settings file in Notepad, then restart the
site:

```powershell
notepad C:\Syllabrary\.env
Restart-WebAppPool -Name Syllabrary
```

## 7. Nightly schedule sync

Once `C:\Syllabrary\deploy\windows\manage.cmd sync_sis` works by hand, add a
nightly task (2:15 AM):

```powershell
$action  = New-ScheduledTaskAction -Execute 'C:\Syllabrary\deploy\windows\manage.cmd' -Argument 'sync_sis' -WorkingDirectory 'C:\Syllabrary'
$trigger = New-ScheduledTaskTrigger -Daily -At 2:15am
Register-ScheduledTask -TaskName 'Syllabrary schedule sync' -Action $action -Trigger $trigger -User 'SYSTEM' -RunLevel Highest
```

**You should see** a line with `Syllabrary schedule sync` and `Ready`. To
run it now: `Start-ScheduledTask -TaskName 'Syllabrary schedule sync'`. If you
set up an [instructor directory](../instructor-directory.md) or a
[department table](../departments.md), each sync reads them too, so they need
no task of their own.

Also add the nightly audit clean-up. It removes audit events older than
`AUDIT_RETENTION_DAYS` in `.env`, and does nothing while that is `0` (keep
everything), so it is safe to add now:

```powershell
$action  = New-ScheduledTaskAction -Execute 'C:\Syllabrary\deploy\windows\manage.cmd' -Argument 'prune_audit_log' -WorkingDirectory 'C:\Syllabrary'
$trigger = New-ScheduledTaskTrigger -Daily -At 1:50am
Register-ScheduledTask -TaskName 'Syllabrary audit clean-up' -Action $action -Trigger $trigger -User 'SYSTEM' -RunLevel Highest
```

And the **hourly health check**, which emails your administrators when a
sync fails, the HTTPS certificate is about to expire, a database update is
waiting, or the audit trail was changed (it needs email: step 8b):

```powershell
$action  = New-ScheduledTaskAction -Execute 'C:\Syllabrary\deploy\windows\manage.cmd' -Argument 'check_health' -WorkingDirectory 'C:\Syllabrary'
$trigger = New-ScheduledTaskTrigger -Once -At 12:05am -RepetitionInterval (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName 'Syllabrary health check' -Action $action -Trigger $trigger -User 'SYSTEM' -RunLevel Highest
```

**You should see** a line with `Syllabrary health check` and `Ready`.

## 8. Backups

Everything is in the database, so your database team's SQL Server backups
cover Syllabrary; make sure the `syllabrary` database is included. Also back
up `C:\Syllabrary\.env` (it holds the secret key and database password) and
the `C:\Syllabrary\data` folder with the server's regular backups.

The backups hold faculty information and keys, so **ask for them to be
encrypted**:

- **The database:** ask the database team to use SQL Server's backup
  encryption (`BACKUP DATABASE ... WITH ENCRYPTION`) or Transparent Data
  Encryption on the `syllabrary` database. Azure SQL encrypts backups
  automatically.
- **`.env` and `data`:** ask that the server's backup tool encrypts them, or
  that the drive holding `C:\Syllabrary` and its backups uses BitLocker.

Syllabrary can't see SQL Server's backups. Either ask the database team to
run `C:\Syllabrary\deploy\windows\manage.cmd record_backup` after each
backup, or add `BACKUP_MAX_AGE_HOURS=0` to `C:\Syllabrary\.env` so the health
check doesn't expect any
([Backups Syllabrary can see](../site-health.md#backups-syllabrary-can-see)).

A backup is only proven when it restores. Ask the database team to include
the `syllabrary` database in their regular restore drills (SQL Server's
`RESTORE VERIFYONLY` checks the file; an actual restore to a scratch
database proves it). After a successful drill, running
`C:\Syllabrary\deploy\windows\manage.cmd record_backup --verified` makes
the result show on the **Site check** page.

## 8a. Security settings for this server

The installer already runs Syllabrary under its own low-privilege IIS
identity (`IIS AppPool\Syllabrary`), which can only read the program
folder and write to `logs` and `data`; makes `.env` readable only by
administrators, SYSTEM and that identity; hides `.env`, `venv` and `.git`
from the web; and stops IIS advertising its version. The security headers
(Content Security Policy and the rest) come from Syllabrary itself.

Once HTTPS works (step 5), add these to `C:\Syllabrary\.env` and restart
(`Restart-WebAppPool -Name Syllabrary`):

```
DJANGO_HSTS_SECONDS=3600
```

After a week without problems, raise it to `31536000` (one year).

Ask IT for:

- **TLS settings:** only TLS 1.2 and 1.3 on this server. Most institutions apply
  this with their Windows Server security baseline.
- **Windows updates:** this server in the normal monthly patching.
- **Logs:** Syllabrary's log, including the audit trail of who did what, is
  in `C:\Syllabrary\logs`. Ask IT to collect that folder with their log
  agent. For a log system that reads JSON, add `LOG_FORMAT=json` to `.env`.
  IIS's own request logs (in `C:\inetpub\logs\LogFiles`) record each
  visitor's address. Because IIS passes requests to Syllabrary on the same
  server, Syllabrary's audit lines may show `127.0.0.1` instead; match the
  two by time when you need an address.

## 8b. Email alerts

Ask IT for your institution's mail relay's name and port, permission for this server
to send through it, and an approved sender address (the request to copy is in
[Set up email](../site-health.md#set-up-email)). Add their answers to
`C:\Syllabrary\.env` (`notepad C:\Syllabrary\.env`):

```
EMAIL_HOST=smtp-relay.example.edu
EMAIL_PORT=25
DEFAULT_FROM_EMAIL=Syllabus Library <syllabus-noreply@example.edu>
ALERT_EMAILS=webadmin@example.edu
SYLLABRARY_SITE_URL=https://syllabus.example.edu
```

(With a relay that needs a login, usually port 587, also add
`EMAIL_USE_TLS=true`, `EMAIL_HOST_USER=...` and `EMAIL_HOST_PASSWORD=...`.)
Save, then restart and send a test email:

```powershell
Restart-WebAppPool -Name Syllabrary
C:\Syllabrary\deploy\windows\manage.cmd send_test_email you@example.edu
```

**You should see** `Sent to you@example.edu`. Then open **Site check** in
Syllabrary's top menu and fix anything red
([Site check, email and health alerts](../site-health.md)).

## 9. Updating

If you keep a test copy (see [Running Syllabrary](../operations.md)),
update it first, check it for a day, then update production the same way.

Before you update, ask your database team for a fresh backup of the
`syllabrary` database (or check that last night's finished), and note the
version you have now:

```powershell
cd C:\Syllabrary
git describe --tags --always
```

Then download the list of versions and switch to the newest **released** one
(a version tag such as `v1.2.0`):

```powershell
git fetch --tags origin
git -c versionsort.suffix=- tag -l "v*" --sort=-v:refname | Select-Object -First 5
git -c advice.detachedHead=false checkout v1.2.0
powershell -ExecutionPolicy Bypass -File .\deploy\windows\install.ps1
```

Use the first version the `git tag` line lists in place of `v1.2.0`. If it
lists nothing, no version has been released yet: run `git checkout main` and
`git pull` instead, which gets the newest code (it may include changes still
being tested).

(Without Git, download and unzip the new version over `C:\Syllabrary`, keeping
your `.env`, then run the installer.) It stops the site for the minute or
two the update takes (Windows can't replace files a running site has open),
keeps your settings, updates the packages (to the exact, checked versions in `requirements-lock.txt`) and the
database, restarts the site, and runs the **smoke test** (the site's main
pages, database updates and security headers). **You should see**
`Every check passed.` and then `Syllabrary is running in IIS`. If a check
shows `FAIL`, the installer stops with a message: go back to the version you
noted (below).

Unlike the Linux helpers, the Windows installer does **not** roll back by
itself, because the database belongs to your database team: going back
needs their backup.

Security fixes to Syllabrary and its Python packages arrive as new versions:
watch the repository on GitHub for releases and security advisories
(**Watch**, **Custom**, **Releases** and **Security alerts**). Windows
itself is patched by Windows Update (or your WSUS, Intune or Configuration
Manager policy, like your other servers). Python gets a patch release every
two months or so: install it over the old one from python.org (same
"Install for all users" choice), then run the installer again.

**Going back to an earlier version.** If an update causes a problem, switch
the code back to the version you noted (for example
`git -c advice.detachedHead=false checkout v1.1.0`), ask the database team to
restore the backup made just before the update, then run the installer
again. Do both: the new version may have changed the database. To check the
site at any time:

```powershell
C:\Syllabrary\deploy\windows\manage.cmd smoke_test --url http://127.0.0.1 --host localhost
```

## 10. Troubleshooting

| Problem | What to do |
|---|---|
| See Syllabrary's log | Open the newest file in `C:\Syllabrary\logs`. |
| "HTTP Error 502.3 - Bad Gateway" or "502.5" | Python didn't start. Read the log; usually the database address in `.env` is wrong, or Python packages are missing (run the installer again). |
| "HTTP Error 500.19" | HttpPlatformHandler isn't installed (step 2.2), or the URL Rewrite module isn't and `web.config` has a rewrite rule. |
| "Bad Request (400)" | The address you typed isn't in `DJANGO_ALLOWED_HOSTS` in `.env`. Add it, then `Restart-WebAppPool -Name Syllabrary`. |
| "CSRF verification failed" when signing in | Use the `https://` address; finish step 5. |
| `healthz` says `database unavailable` | See [Checking the connection](databases.md#checking-the-connection). For SQL Server, also check the SQL login can sign in, and that the server allows SQL logins (mixed-mode authentication). |
| Installer: "Python is not installed" | Install it for all users (step 2.3), then close and reopen PowerShell. |
| Installer: "running scripts is disabled" | Start it exactly as in step 4 (with `-ExecutionPolicy Bypass`). |
| Asking for help | `powershell -ExecutionPolicy Bypass -File C:\Syllabrary\deploy\windows\support-bundle.ps1` collects versions, IIS state, recent logs and health results, with every secret removed, into one zip to attach to a [GitHub issue](https://github.com/mrothlis/syllabrary/issues). Logs can still mention names, so look inside first. |

## 11. Removing it

```powershell
Import-Module WebAdministration
Stop-Website -Name Syllabrary
Stop-WebAppPool -Name Syllabrary
Start-Sleep -Seconds 5
Remove-Website -Name Syllabrary
Remove-WebAppPool -Name Syllabrary
Unregister-ScheduledTask -TaskName 'Syllabrary schedule sync' -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'Syllabrary audit clean-up' -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'Syllabrary health check' -Confirm:$false -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force C:\Syllabrary
```

Ask your database team to remove the `syllabrary` database once you no
longer need its data, and restart the **Default Web Site** if you use it.

## Appendix: try it on a Windows 10 or 11 PC (no IIS, no Docker)

For a test copy on your own PC that only you can open. It changes nothing
system-wide: no IIS, no Windows features, no services, and it uses a port you
choose (here **8001**; pick another if something already answers there). It
uses SQLite, which is fine for a trial but not for real use.

1. Install **Python 3.14** from python.org (step 2.3; "for all users" is not
   needed here) and **Git** (step 2.4).
2. In an ordinary PowerShell window (not as administrator):

   ```powershell
   cd $HOME\Documents
   git clone https://github.com/mrothlis/syllabrary.git
   cd syllabrary
   py -3 -m venv venv
   .\venv\Scripts\python.exe -m pip install --require-hashes -r requirements-lock.txt
   ```

3. Write the settings file. This makes a random secret key and keeps the
   database in the `data` folder:

   ```powershell
   $key = .\venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(50))"
   $db = "sqlite:///" + ((Get-Location).Path -replace '\\', '/') + "/data/syllabrary.sqlite3"
   New-Item -ItemType Directory -Force data | Out-Null
   Set-Content -Encoding utf8 .env -Value @(
     "DJANGO_SECRET_KEY=$key",
     "DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1",
     "DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:8001,http://127.0.0.1:8001",
     "TIME_ZONE=America/New_York",
     "DATABASE_URL=$db"
   )
   ```

   Add any other settings now, such as `SYLLABRARY_STARTER_TEMPLATE=false` or
   the Banner lines from [Set up](set-up.md#banner-9-public-class-search)
   (with `BANNER_SSB_SNAPSHOT_DIR=data\banner`).
4. Set up the database and create your login:

   ```powershell
   .\venv\Scripts\python.exe manage.py migrate
   .\venv\Scripts\python.exe manage.py collectstatic --noinput
   .\venv\Scripts\python.exe manage.py setup_site
   .\venv\Scripts\python.exe manage.py createsuperuser
   ```

5. Start it, and leave the window open while you use it:

   ```powershell
   .\venv\Scripts\python.exe -m waitress --listen=127.0.0.1:8001 config.wsgi:application
   ```

   Open <http://localhost:8001>. **Ctrl+C** stops it. Each command prints a
   warning (`syllabrary.W002`) that sign-in cookies can travel over plain
   HTTP; on your own PC, at `localhost`, that is expected.

Wherever the other guides say `python manage.py`, type
`.\venv\Scripts\python.exe manage.py` in the `syllabrary` folder. To remove
it, delete the folder.
