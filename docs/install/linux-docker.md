# Install Syllabrary on a Linux server with Docker

This is the **recommended and most tested** way to install Syllabrary. For
other choices (Windows Server, Azure, AWS, Google Cloud, a Linux server
without Docker, other databases), see [all the ways to install](../INSTALL.md).

This guide takes you from an empty server to a working Syllabrary site that
faculty can sign in to and students can browse. It assumes you have **never
run a Linux server before**. Every command is written out in full, and after
each one the guide says what you should see. If something looks different,
the [Troubleshooting](#part-18-troubleshooting) part says what to do.

Plan on about **two hours** of hands-on time, plus however long your IT
department takes to give you a server and a web address. The guided
`setup` command ([Part 3.1](#31-the-quick-way-one-guided-command)) does the
server part in about 15 minutes.

Syllabrary contains nothing specific to any one institution. Your name, logo,
colors, policy wording and connections are all settings, so you never change
the code.

> **Only want a quick look?** You can try Syllabrary on your own Windows or
> Mac computer in about 20 minutes, with fictional sample data. See
> [Appendix A](#appendix-a-try-it-on-your-own-windows-or-mac-computer).

## Contents

- [Part 0. Before you start](#part-0-before-you-start)
- [Part 1. Connect to your server](#part-1-connect-to-your-server)
- [Part 2. Prepare the server](#part-2-prepare-the-server)
- [Part 3. Download Syllabrary](#part-3-download-syllabrary)
- [Part 4. Install Docker](#part-4-install-docker)
- [Part 5. Answer three setup questions](#part-5-answer-three-setup-questions)
- [Part 6. Start Syllabrary](#part-6-start-syllabrary)
- [Part 7. Create your administrator login](#part-7-create-your-administrator-login)
- [Part 8. Make it look like your institution](#part-8-make-it-look-like-your-institution)
- [Part 9. Load your course schedule](#part-9-load-your-course-schedule)
- [Part 10. Give faculty their logins](#part-10-give-faculty-their-logins)
- [Part 11. Import existing syllabi (optional)](#part-11-import-existing-syllabi-optional)
- [Part 12. Link syllabi from your LMS](#part-12-link-syllabi-from-your-lms)
- [Part 13. Single sign-on (SSO)](#part-13-single-sign-on-sso)
- [Part 14. Schedule nightly backups and syncs](#part-14-schedule-nightly-backups-and-syncs)
- [Part 15. Backups and restoring](#part-15-backups-and-restoring)
- [Part 16. Updating to a new version](#part-16-updating-to-a-new-version)
- [Part 17. Go-live checklist](#part-17-go-live-checklist)
- [Part 18. Troubleshooting](#part-18-troubleshooting)
- [Part 19. Removing Syllabrary](#part-19-removing-syllabrary)
- [Appendix A. Try it on your own Windows or Mac computer](#appendix-a-try-it-on-your-own-windows-or-mac-computer)
- [Appendix B. Common settings](#appendix-b-common-settings)
- [Appendix C. Other kinds of setup](#appendix-c-other-kinds-of-setup)
- [Appendix D. Command cheat sheet](#appendix-d-command-cheat-sheet)

---

## Part 0. Before you start

### 0.1 What you will end up with

- One Linux server running three small programs, each in its own
  "container" (a sealed box that holds a program and everything it needs):
  - **app**: Syllabrary itself.
  - **db**: its PostgreSQL database, where everything is stored.
  - **caddy**: a web server that provides HTTPS (the padlock in the browser).
- One helper command, `syllabrary.sh`, that does every job in this guide:
  start, stop, check, back up, restore, update.
- Nightly backups, and (if you want) a nightly copy of the course schedule
  from your student information system (SIS).

Syllabrary never changes anything in your SIS or LMS, and it stores no
student records.

### 0.2 What to ask your IT department for

Most of this guide you can do yourself. These things usually need someone in
IT. You can copy this list into an email or a ticket.

> **Request: a server for Syllabrary (syllabus library)**
>
> 1. **A virtual machine** running **Ubuntu Server 24.04 LTS** with 2 CPU
>    cores, 4 GB of memory and 40 GB of disk. (Syllabrary is light: this is
>    enough for a few thousand course sections.)
> 2. **A login on that machine with sudo (administrator) rights**, that I can
>    reach with SSH from my office computer.
> 3. **Outbound internet access** from the server to download software and
>    updates: `github.com`, `download.docker.com`, `registry-1.docker.io`,
>    `production.cloudflare.docker.com`, `pypi.org`,
>    `files.pythonhosted.org`, `archive.ubuntu.com` and `security.ubuntu.com`
>    (and `acme-v02.api.letsencrypt.org` if we use Let's Encrypt).
> 4. **A web address** (a DNS name) such as `syllabus.example.edu`, pointing
>    at the server's IP address.
> 5. **Firewall openings**: ports **80 and 443** (web) from everyone who
>    should see the library (usually the whole internet, since syllabi are
>    public), and port **22** (SSH) from our office network only.
> 6. **An HTTPS certificate**: either permission to use a free Let's Encrypt
>    certificate (this needs ports 80 and 443 open to the internet), or a
>    certificate for the web address above as two PEM files: the certificate
>    (with its intermediate certificates) and its private key, without a
>    password.
> 7. **Email for alerts**: the name and port of your institution's mail relay
>    (SMTP), permission for this server to send through it, and an approved
>    sender address such as `syllabus-noreply@example.edu`. Syllabrary uses
>    it only to email its administrators when something goes wrong.

You will also want these, which are decisions rather than IT tasks:

- **Approvals.** Your institution's software, security, accessibility and
  records reviews, and whatever contract or purchasing review applies to new
  software, even free software. Start these early.
- **Where the course schedule comes from.** Best is a live connection: two
  read-only views of the schedule that the team running your SIS creates (the
  request is written for you), or, for Ellucian Banner 9, written approval
  from whoever runs Banner to read its public class search. A file export is
  the fallback. See [Part 9](#part-9-load-your-course-schedule).
- **Approved policy wording** for statements that go on every syllabus
  (accessibility, academic integrity and so on).
- **Recommended: an official department table** as a read-only view from
  the team that runs the SIS (ask at the same time as the schedule views), so
  chairs see exactly their department's courses. Banner's public course
  catalog fills departments in until it is ready. The request to send is in
  [departments.md](../departments.md#step-1-send-the-request-to-your-it-department).

### 0.3 What you need on your own computer

Only a **terminal**, the program you use to type commands to the server:

- **Windows 10 or 11**: open the **Start** menu, type `PowerShell`, and open
  **Windows PowerShell** (or **Terminal**). It already includes `ssh`.
- **Mac**: open **Finder, Applications, Utilities, Terminal**.

### 0.4 How to read this guide

- Text in a gray box like this is a command:

  ```sh
  echo hello
  ```

  Copy the whole box and paste it into the terminal, then press **Enter**.
  Run boxes one at a time, in order, and wait for each to finish (the
  prompt, ending in `$`, comes back) before the next.
- **Pasting** into a terminal: in Windows PowerShell or Terminal,
  **right-click** or press **Ctrl+V**. On a Mac, press **Cmd+V**.
- Words in CAPITALS such as `YOUR-USERNAME` are placeholders. Replace them,
  including the capitals, with your own value.
- Many commands start with **`sudo`**, which means "do this as the
  administrator". The first time, it asks for **your own password**. While
  you type it, **nothing appears on screen**, not even dots. That is normal:
  type it and press Enter.
- To **stop** a command that is running too long, press **Ctrl+C**.
- "**You should see**" tells you what a successful step looks like. Exact
  numbers, dates and version numbers will differ.

---

## Part 1. Connect to your server

IT will give you the server's name or IP address and your username. In your
terminal, type this, using your details:

```sh
ssh YOUR-USERNAME@SERVER-NAME-OR-IP
```

The first time, you see a question like *"The authenticity of host ... can't
be established. Are you sure you want to continue connecting
(yes/no/[fingerprint])?"* Type `yes` and press Enter. Then type your password
(nothing shows while you type) and press Enter.

**You should see** a welcome message and a prompt like:

```text
YOUR-USERNAME@syllabus-server:~$
```

You are now typing commands **on the server**. Everything from here on
happens there, until the guide says otherwise. To disconnect later, type
`exit`.

---

## Part 2. Prepare the server

### 2.1 Install the latest updates

```sh
sudo apt update && sudo apt upgrade -y
```

This takes 1 to 10 minutes. If a purple screen asks which services to
restart, press **Enter** to accept.

**You should see** the prompt come back. If the last lines mention
`*** System restart required ***`, restart the server:

```sh
sudo reboot
```

Wait about a minute, then connect again as in [Part 1](#part-1-connect-to-your-server).

### 2.2 Install the tools the guide uses

```sh
sudo apt install -y git curl nano
```

**You should see** either a list of installed packages or
`... is already the newest version`.

### 2.3 Set the server's time zone

Nightly jobs run by the server's clock, so set it to your institution's time
zone. Replace `America/New_York` with your own zone name, for example
`America/Chicago`, `Europe/London`, `Africa/Johannesburg`, `Asia/Singapore`
or `Australia/Sydney` (`timedatectl list-timezones` lists them all):

```sh
sudo timedatectl set-timezone America/New_York
timedatectl
```

**You should see** a line like `Time zone: America/New_York (EST, -0500)`.

### 2.4 Turn on the server's firewall (skip if IT manages it for you)

Ask IT first: some institutions manage firewalls elsewhere and prefer you leave
this alone. If they say go ahead, run these **in this order**. The first line
keeps your SSH connection open, so don't skip it.

```sh
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
sudo ufw status
```

**You should see** `Status: active` and the three rules (`OpenSSH`, `80/tcp`,
`443/tcp`), each listed for IPv4 and IPv6.

---

## Part 3. Download Syllabrary

Syllabrary goes in the folder `/opt/syllabrary`:

```sh
cd /opt
sudo git clone https://github.com/mrothlis/syllabrary.git
cd /opt/syllabrary
ls
```

**You should see** a list of files that includes `syllabrary.sh`,
`docker-compose.yml` and `docs`.

> **If it asks for a username and password**, the project's GitHub page is
> not public yet. Ask the project's owner to give your GitHub account access,
> then use your GitHub username and a
> [GitHub personal access token](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
> (not your GitHub password) when asked.

> **Every command from here on is run inside `/opt/syllabrary`.** If you
> disconnect and come back later, first type:
>
> ```sh
> cd /opt/syllabrary
> ```

### 3.1 The quick way: one guided command

One command does Parts 4 to 7 and Part 14 for you, asking only what it
must (about 15 minutes, mostly downloads):

```sh
sudo ./syllabrary.sh setup
```

In order, it installs Docker, asks the setup questions (Part 5), starts
Syllabrary (Part 6), creates your administrator login (Part 7), sets up
email alerts and sends a test email (Part 14.1; you can skip this), and
schedules the nightly backup, the hourly health check and **automatic
updates** (Part 14). It ends with `sudo ./syllabrary.sh check` and says
what to do next. You can stop at any point and run it again: each step
keeps what is already done.

**You should see**, at the end, `Everything checked is working.` (or a
short list of notes, each saying how to fix it) and then `Setup is
finished. What's next:`. Go on with [Part 7.3, Sign in](#73-sign-in), then
Part 8. Parts 4 to 7 below explain each step, if you'd rather do them one
at a time or want to know what each one asked.

---

## Part 4. Install Docker

Docker runs Syllabrary's containers. The helper installs it from Docker's
official source:

```sh
sudo ./syllabrary.sh install-docker
```

This takes about 2 minutes. **You should see**, at the end:

```text
Docker version 29.x.x, build ...
Docker Compose version v5.x.x

Docker is installed. Next: sudo ./syllabrary.sh configure
```

If it stops with an error about downloading, the server can't reach the
internet; see [Troubleshooting](#the-server-cant-download-anything).

---

## Part 5. Answer three setup questions

```sh
sudo ./syllabrary.sh configure
```

It asks three questions. Type your answer and press **Enter**, or press
**Enter** to accept the suggestion shown in `[brackets]`.

### Question 1: Web address

Type the address people will use, **without** `https://`, for example
`syllabus.example.edu`.

Leave it **blank** only for a private test that you will open from the
server itself.

### Question 2: How should HTTPS work?

HTTPS gives your site the padlock, and LMSs and browsers expect it. Pick one:

| Answer | Choose it when | What you need |
|---|---|---|
| `automatic` | Your site will be on the public internet. **Recommended.** | The web address is in public DNS pointing at this server, and ports 80 and 443 are open to the internet. A free certificate comes from Let's Encrypt and renews itself. |
| `own-certificate` | IT gave you certificate files, or the server is only reachable on your internal network. | Two files, copied in [step 5.1](#51-only-for-own-certificate-copy-in-your-certificate-files). |
| `test-certificate` | You want to try the server before the real certificate is ready. | Nothing. Browsers show a warning ("Your connection is not private") that you click past. **Not for real use.** |
| `none` | Your institution puts its own web server or load balancer in front, and it handles HTTPS. | Then you are also asked whether that web server is on another computer. See [Appendix C](#c3-an-existing-web-server-or-load-balancer-in-front). |

### Question 3: Time zone

Your institution's time zone, such as `America/New_York` or `Europe/London`.
The suggestion is the server's own time zone (set in step 2.3); press Enter to
accept it if it's right.

### Question 4: Which copy is this?

| Answer | Choose it for |
|---|---|
| `production` | The real site faculty and students use. |
| `test` | A second copy where you try each update and setting change before production (recommended; see [Running Syllabrary](../operations.md#dev-test-and-production)). Every page shows a **TEST SITE** banner and search engines are asked not to list it. |
| `development` | A copy for someone changing the code. Shows a **DEVELOPMENT SITE** banner. |

**You should see:**

```text
Settings saved in .env

  Web address:  syllabus.example.edu
  HTTPS:        automatic
  Time zone:    America/New_York
  This copy:    production

Backups will be encrypted. The passphrase is in:
  /opt/syllabrary/backup-passphrase
IMPORTANT: copy that passphrase to a safe place now (your password manager or
your IT department's secrets vault). Without it, nobody can restore a backup,
for example after this server is lost. Show it with:  sudo cat /opt/syllabrary/backup-passphrase

Next: sudo ./syllabrary.sh start
```

This wrote your settings to a file named `.env` in `/opt/syllabrary`. It
holds a secret key and a database password that were made up for you at
random. Keep this file private, and don't change those two values.

It also made a **backup passphrase** in the file
`/opt/syllabrary/backup-passphrase`, so the backups in Part 15 are
encrypted. Do this now, before going on:

1. Show the passphrase: `sudo cat /opt/syllabrary/backup-passphrase`
2. Copy the line it prints into your institution's password manager (or
   wherever your IT department keeps secrets), labeled "Syllabrary backup
   passphrase". It must be stored **off this server**: if the server is
   lost, the backups can only be opened with this passphrase.

You can run `configure` again at any time to change your answers: it suggests your
current answers in `[brackets]`, keeps the secret key and password, and
saves a copy of the old file first. The settings in the file are explained in
[Appendix B](#appendix-b-common-settings).

### 5.1 Only for `own-certificate`: copy in your certificate files

Syllabrary needs two files in **PEM** format (text files that begin with
`-----BEGIN`):

| Put this | At this exact path on the server |
|---|---|
| The certificate, followed by any intermediate (chain) certificates | `/opt/syllabrary/data/certs/certificate.pem` |
| The private key, without a password | `/opt/syllabrary/data/certs/private-key.pem` |

The simplest way is to paste them. Open each certificate file on your own
computer in Notepad (Windows) or TextEdit (Mac) and copy all of its text.
Then on the server:

```sh
sudo nano /opt/syllabrary/data/certs/certificate.pem
```

Paste (right-click, or Cmd+V), then save and close: press **Ctrl+O**,
**Enter**, then **Ctrl+X**. If IT gave you the chain as a separate file,
paste it into the same file, directly below the certificate. Do the same for
the key:

```sh
sudo nano /opt/syllabrary/data/certs/private-key.pem
```

Then protect the key so only the administrator can read it:

```sh
sudo chmod 600 /opt/syllabrary/data/certs/private-key.pem
```

> **If IT gave you a `.pfx` or `.p12` file** instead, convert it on the
> server. First copy it there from your own computer (run this on **your
> computer**, not the server):
>
> ```sh
> scp PATH-TO/certificate.pfx YOUR-USERNAME@SERVER-NAME-OR-IP:~/
> ```
>
> Then, back on the server (it asks for the `.pfx` password each time):
>
> ```sh
> cd /opt/syllabrary
> sudo openssl pkcs12 -in ~/certificate.pfx -nokeys -out data/certs/certificate.pem
> sudo openssl pkcs12 -in ~/certificate.pfx -nocerts -nodes -out data/certs/private-key.pem
> sudo chmod 600 data/certs/private-key.pem
> rm ~/certificate.pfx
> ```

---

## Part 6. Start Syllabrary

```sh
sudo ./syllabrary.sh start
```

The first start downloads everything, which takes **2 to 10 minutes**. Later
starts take seconds. On a released version, it downloads the project's
published, signed image instead of building one on your server
([Releases](../releases.md)); before the first release it builds the image
here, which takes longer. It then runs a short **smoke test**: it asks the
site for its main pages and checks the database and security settings.
**You should see**, at the end:

```text
  OK    Web server and database answer (/healthz)
  ...
Every check passed.

Syllabrary is running at https://syllabus.example.edu
```

Now check that every part is healthy:

```sh
sudo ./syllabrary.sh check
```

**You should see** a list of `OK` lines. `NOTE` lines are reminders, not
errors. At this stage it is normal to see
`PROBLEM` for **no administrator** (you fix it in Part 7) and `NOTE` lines
for the schedule and backups. Any
other `PROBLEM` line says how to fix it.

Open the web address in your browser. **You should see** the Syllabrary home
page, titled **Syllabus Library**, with a search box and no syllabi yet.

> With `test-certificate`, the browser first warns that the connection is not
> private. Choose **Advanced**, then **Continue** (or **Proceed**). This is
> expected only for the test certificate.

Syllabrary now starts by itself whenever the server restarts.

---

## Part 7. Create your administrator login

### 7.1 Create the login

```sh
sudo ./syllabrary.sh create-admin
```

It asks for a **username** (for example your usual username), an **email
address** (optional; press Enter to skip) and a **password**, twice. Nothing
shows while you type the password. Use a long, strong one: this login can
change everything.

**You should see** `Superuser created successfully.`

### 7.2 The starter syllabus template

A template is the list of sections every syllabus has (course description,
grading, policies and so on). Syllabrary loaded a starter template the first
time it started, so there is nothing to do here; you will edit it in Part 8.
The starter lists the sections most published syllabi carry, with no policy
wording from any institution: you will rename, add and remove sections to
match your own rules.

### 7.3 Sign in

Go to your web address followed by `/admin/`, for example
`https://syllabus.example.edu/admin/`, and sign in with the login you just
made. The first time, it asks you to **set up two-factor sign-in**: scan
the QR code with an authenticator app on your phone (Microsoft
Authenticator, Google Authenticator, Duo Mobile or your password manager),
type the six-digit code it shows, and save the ten recovery codes it gives
you (in your password manager, or printed). From then on, each sign-in asks
for your password and a code from the app. See
[Multi-factor authentication](../security.md#multi-factor-authentication).

**You should see** **Site administration** with a line saying **Site
health** above a list of things you can manage.

Run the check again; the problem from Part 6 is gone:

```sh
sudo ./syllabrary.sh check
```

---

## Part 8. Make it look like your institution

Everything in this part is done in the browser, in the admin
(`/admin/`). Nothing needs the server's terminal. After you sign in,
**My syllabi** shows a **Get started** checklist that ticks off these steps
as you finish them, with a link to each one.

1. **Site settings.** Choose **Site settings**, then the one entry in the
   list, named after your site title (at first **Syllabus Library**). Fill
   in:
   - **Institution name** and **Site title** (shown in the header and in
     browser tabs).
   - A logo: either **Upload a logo** (a PNG, JPEG or WebP picture up to
     1 MB) or a **Logo URL** for a logo already on a web server, such as
     your main website. Then **Logo alt text**: what a screen reader says,
     such as "Example University logo". It is required when there's a logo.
   - **Primary color** for the header. Click the color box to pick one.
     White text sits on it, so pick a dark color; the hint under the box
     shows the contrast and says whether it is enough (at least 4.5:1).
   - **Footer text**, such as a contact line or a link to your accessibility
     statement.
   - **Help contact**: who faculty should contact when they forget their
     password, such as an email address or a help desk web address. It is
     shown on the sign-in page, the faculty Help page and the quick start.
   - **Name for a section ID**: what your students call the number of one
     class section. Leave `CRN` if you use Banner; otherwise, for example,
     `Class Nbr` or `Section ID`. **Section ID explanation** is optional.
   - **Learning management system**: your institution LMS, so faculty see only
     its steps for adding a syllabus link (or **Other** for all of them).

   Choose **Save**. Open the home page to see the result.
2. **Syllabus template.** Choose **Syllabus templates**, then the starter.
   For each section you can change the title, the help text faculty see, and
   whether it is **required** or **locked** (locked sections show text you
   write, such as approved policy wording, on every syllabus).
3. **Colleges and departments.** With Banner, these fill themselves in from
   the course catalog once the schedule is loaded (Part 9). To add or fix
   them, open **Get started** in the site's menu, then **Departments**: add
   departments with their subject prefixes (such as `ENGL, WRIT`) and
   college, move a subject or a single course, merge or retire departments,
   or, as a fallback, upload a CSV ([departments.md](../departments.md)).
   Better, ask IT for the official department table as a read-only view, so
   it stays up to date by itself. Then choose each
   department's chairs in the admin under **Departments**. Chairs then see a
   compliance view of their own department.
4. **Shared sections.** Under **Shared syllabus text**, add wording that a
   college or department wants on all its syllabi.

Each of these is explained in more depth in the
[administration reference](../admin-reference.md#8-brand-it) and in
[templates.md](../templates.md). To change the page layout itself, see
[theme folder](../admin-reference.md#deeper-changes-with-a-theme-folder);
on this setup the theme folder is `/opt/syllabrary/data/theme`, which the
app sees as `/data/theme`.

---

## Part 9. Load your course schedule

Syllabrary fills in each syllabus from the course schedule: terms, sections,
times, rooms and instructors. **Use course schedule data only. Never load
student records.**

Set the schedule up as a **live connection** if you can: Syllabrary then reads
it straight from your student information system (SIS) every night, and
nobody has to export, copy or upload anything. CSV files are the fallback,
for when no direct connection is possible, or for a pilot while IT sets the
connection up.

| Way | Good for | Needs IT? |
|---|---|---|
| [9.1 Read-only views of your SIS (recommended)](#91-read-only-views-of-your-sis-recommended) | Any SIS whose database IT can query: Banner, Colleague, PeopleSoft, Jenzabar and others | IT creates two views and a read-only account |
| [9.2 Banner 9 public class search](#92-banner-9-public-class-search) | Ellucian Banner 9 with public "Browse Classes", before views are ready | Written approval from whoever runs Banner |
| [9.3 Fallback: files in a folder, synced nightly](#93-fallback-files-in-a-folder-synced-nightly) | An SIS with no direct connection possible | Someone to set up a nightly export |
| [9.4 Fallback: upload files in the browser](#94-fallback-upload-files-in-the-browser) | A pilot before any connection exists, or a one-off fix | No, if you can get a schedule export |

Whichever way you choose, the columns are the same; they are listed in
[sis-adapters.md](../sis-adapters.md#the-schedule-columns).

### 9.1 Read-only views of your SIS (recommended)

1. **Ask IT for the views.** Send the team that runs your SIS the
   ready-made request in
   [sis-adapters.md, Step 1](../sis-adapters.md#step-1-send-the-request-to-your-it-department).
   It asks for two read-only views, `syllabrary_terms` and
   `syllabrary_sections`, and an account that can read only those. The same
   page has an example Banner view for them. They tell you the database
   address, the account name and its password.
2. Open the settings file:

   ```sh
   sudo nano /opt/syllabrary/.env
   ```

   Use the arrow keys to find the line `SIS_ADAPTER=csv` near the bottom,
   and change it to these two lines, with IT's details (for Banner, the
   database is Oracle and the last part is its service name):

   ```ini
   SIS_ADAPTER=sql
   SIS_DATABASE_URL=oracle://syllabrary_ro:PASSWORD@db.example.edu:1521/PROD
   ```

   If the password has `@`, `:` or `/` in it, write them as `%40`, `%3A` and
   `%2F`. For an Oracle database (Banner) also add this line, so the next
   restart installs the database driver (`sqlserver` or `mysql` for those
   databases; PostgreSQL needs nothing):

   ```ini
   DATABASE_DRIVERS=oracle
   ```

   Save and close: **Ctrl+O**, **Enter**, **Ctrl+X**.
3. Restart, then list the terms the view offers:

   ```sh
   sudo ./syllabrary.sh restart
   sudo ./syllabrary.sh sync --list-terms
   ```

   **You should see** one line per term, such as `202702  Spring 2027`. If
   you see a message instead, it says what is wrong: a refused password, a
   firewall between the two servers, or a missing column.
4. Load the schedule:

   ```sh
   sudo ./syllabrary.sh sync
   ```

   **You should see** a line like `Synced 2 terms and 1250 sections: 1250
   new, 0 changed, 0 no longer listed.`

From now on the nightly sync ([Part 14](#part-14-schedule-nightly-backups-and-syncs))
reads the views every night, and the menu shows **Schedule sync** instead of
**Import schedule**. Ask IT for the [instructor directory](../instructor-directory.md)
and [department table](../departments.md) views at the same time; the same
account can read all of them.

### 9.2 Banner 9 public class search

This reads the same public **Browse Classes** pages any visitor can see. It
needs no database account, so it is a quick way to connect Banner while IT
works on views. It never signs in and never reads student data. **Get written
approval from whoever runs your Banner first**, because these pages are not
an official Ellucian interface and the sync adds load to them.

1. Find your class search address. Open your institution's Banner **Browse
   Classes** page in a browser. The address looks like
   `https://banner.example.edu/StudentRegistrationSsb/ssb/term/termSelection?mode=search`.
   You need the part up to and including `StudentRegistrationSsb`.
2. Open the settings file:

   ```sh
   sudo nano /opt/syllabrary/.env
   ```

   Use the arrow keys to find the lines `SIS_ADAPTER=csv` and
   `SIS_CSV_DIR=/data/schedule` near the bottom, and change them to these
   five lines (with your address). `BANNER_SSB_DESCRIPTIONS` and
   `BANNER_SSB_OUTCOMES` also copy each course's catalog description and
   learning outcomes; leave them out if you don't want them.
   `BANNER_SSB_SNAPSHOT_DIR` saves Banner's data in `data/banner` first and
   syncs from that saved copy, so a dropped connection never loses work.

   ```ini
   SIS_ADAPTER=banner_ssb
   BANNER_SSB_URL=https://banner.example.edu/StudentRegistrationSsb
   BANNER_SSB_DESCRIPTIONS=true
   BANNER_SSB_OUTCOMES=true
   BANNER_SSB_SNAPSHOT_DIR=/data/banner
   ```

   Save and close: **Ctrl+O**, **Enter**, **Ctrl+X**.
3. Restart so the change takes effect, and list the terms Banner offers:

   ```sh
   sudo ./syllabrary.sh restart
   sudo ./syllabrary.sh sync --list-terms
   ```

   **You should see** one line per term, such as `202702  Spring 2027`.
   The number is the **term code**.
4. Sync the terms you need, using their codes:

   ```sh
   sudo ./syllabrary.sh sync --term 202702
   ```

   **You should see** progress lines while it downloads (`Term 202702:
   descriptions 250 of 1039 ...`), then `Saved term 202702: ...` and
   `Synced 1 terms and ... sections`.

   The first download with descriptions and outcomes takes roughly 40
   minutes per 1,000 courses, because it waits a second between requests to
   be gentle on Banner. If the connection drops, it tries again by itself.
   If it stops anyway, run the same command again: it picks up where it
   stopped. Later downloads take a minute or two.
5. Departments and colleges come from Banner's course catalog by themselves:
   every sync reads it afterwards and adds any subject that has no
   department yet. To do it now:

   ```sh
   sudo ./syllabrary.sh manage sync_departments --term 202702
   ```

   It only fills gaps; chairs are chosen in **Admin, Departments**, and
   anything you change on the **Departments** page (in **Get started**) stays
   as you set it. If your Banner's catalog search is closed, add departments
   by hand on that page (Part 8), ask IT for the official table
   ([departments.md](../departments.md)), or skip them: everything else works
   without departments.

From then on, `sudo ./syllabrary.sh sync` (and the nightly job in Part 14)
refreshes every saved term, or the terms in `SIS_SYNC_TERMS`, and syncs them.
If a download fails, the sync uses the last complete copy and reports the
error. To add a term later, sync it once with `--term`.

Banner's public search usually shows an email for only some instructors (on
one institution, 66 of 400). Part 10 shows how to add the rest; do it before
creating faculty logins.

### 9.3 Fallback: files in a folder, synced nightly

Use this only when no direct connection (9.1 or 9.2) is possible. It still
runs by itself every night, from files your SIS exports.

Put `terms.csv` and `sections.csv` (the
[schedule columns](../sis-adapters.md#the-schedule-columns); Excel can make
them with **File, Save As, CSV UTF-8**) in `/opt/syllabrary/data/schedule/` on the
server. To copy them from **your computer** (run this on your computer, in
the folder that holds the files):

```sh
scp terms.csv sections.csv YOUR-USERNAME@SERVER-NAME-OR-IP:~/
```

Then on the server:

```sh
cd /opt/syllabrary
sudo mv ~/terms.csv ~/sections.csv data/schedule/
sudo ./syllabrary.sh sync
```

**You should see** a line like `Synced 2 terms and 1250 sections: 1250 new,
0 changed, 0 no longer listed.`

The sync changes only the terms listed in `terms.csv`. If a file leaves out
more than a fifth of a term's sections (or all of them), it keeps them listed
and prints a `Warning:` line saying so. If those sections really were
canceled, run `sudo ./syllabrary.sh sync --allow-drop`. A mistake in a file
(a missing column, a date Syllabrary can't read, a CRN listed twice in one
term) stops the sync with a message naming the file, row and column, and
nothing is saved. Files that use semicolons instead of commas between
columns (Excel does this in some languages) work too.

For the nightly sync, ask IT to have the SIS drop fresh copies of both files
into `/opt/syllabrary/data/schedule/` each night, then turn on the nightly
sync in [Part 14](#part-14-schedule-nightly-backups-and-syncs).

### 9.4 Fallback: upload files in the browser

For a pilot before any connection exists, or to fix something before the
next sync. With a live connection (9.1 or 9.2), the next sync replaces what
you upload for the terms it covers, so fix the data in the SIS too.

1. Sign in as administrator and choose **Import schedule** in the top menu
   (or, once a sync has run, **Schedule sync**, then **Manual upload**).
2. Choose your `terms.csv` and `sections.csv`, then **Import**.

**You should see** a message with how many terms and sections were imported.
Uploading again later updates what changed and never deletes anything. Only
the terms listed in `terms.csv` are changed, so you can upload one term at a
time. A section that is missing from a new upload of its term is marked "no
longer listed" (its syllabus is kept). If an upload is missing more than a
fifth of a term's sections, or all of them, Syllabrary keeps them listed and
shows a warning instead, in case the export was cut short. If the registrar
really did cancel that many, tick **Mark missing sections as no longer
listed** and upload again.

---

## Part 10. Give faculty their logins

Until single sign-on is available ([Part 13](#part-13-single-sign-on-sso)),
faculty sign in with a Syllabrary username and password, or through the LMS.

### 10.1 Add instructor emails (if your schedule lacks them)

Logins are named after the email address (for example `riley.doe` for
`riley.doe@example.edu`), and emails are how SSO will match people later.
If your schedule had no emails, the best fix is the
[instructor directory](../instructor-directory.md) from IT staff (a
read-only view read after every sync; see Part 13). As a one-off fallback,
get a CSV from HR or the registrar with the columns `external_id,name,email`
(details in [instructor-emails.md](../instructor-emails.md)). Copy it to the
server as in 9.3, then:

```sh
cd /opt/syllabrary
sudo mv ~/emails.csv data/import/
sudo ./syllabrary.sh manage import_instructor_emails /data/import/emails.csv --dry-run
```

`--dry-run` only reports what would happen. **You should see** lines like
`Would update 212 instructor emails.` and `Instructors still without an
email: 3.` If that looks right, run it for real:

```sh
sudo ./syllabrary.sh manage import_instructor_emails /data/import/emails.csv
```

(The server's `/opt/syllabrary/data/` folder is what Syllabrary sees as
`/data/`, which is why the command says `/data/import/...`.)

### 10.2 Create the logins

1. In the admin, choose **Instructors**.
2. Tick the instructors who should get a login (the box at the top ticks
   everyone on the page).
3. From the **Action** list, choose **Create logins for selected
   instructors**, then **Go**.

The usernames and passwords appear **once**, on screen. Copy them somewhere
safe and send each person theirs through a channel your institution approves
for passwords. Faculty can change their password after signing in, under
**Change password**.

---

## Part 11. Import existing syllabi (optional)

For a first term, you can turn a folder of last term's Word (`.docx`) and
PDF syllabi into drafts so faculty edit rather than start from nothing.
Files are matched to sections by the 5-digit CRN in the file name (for
example `ENGL1101-20001.docx`). Load the schedule (Part 9) and the template
(Part 7) first.

1. Copy the folder to the server. On **your computer**, from the folder that
   **contains** your syllabi folder:

   ```sh
   scp -r syllabi YOUR-USERNAME@SERVER-NAME-OR-IP:~/
   ```

2. On the server, move it into place:

   ```sh
   cd /opt/syllabrary
   sudo mv ~/syllabi data/import/
   sudo chown -R 1000:1000 data/import
   ```

3. Do a **dry run** first. It saves nothing and writes a report:

   ```sh
   sudo ./syllabrary.sh manage import_syllabi /data/import/syllabi --term 202702 --report /data/import/report.csv
   ```

   **You should see** a summary such as `40 files: 38 would import`, which
   template sections were filled, and any checks against the schedule (for
   example, a file that doesn't name the section's instructor). The report
   is at `/opt/syllabrary/data/import/report.csv`; open it in Excel.
4. When the report looks right, import for real. `--owner` is your admin
   username, used for sections whose instructor has no login yet:

   ```sh
   sudo ./syllabrary.sh manage import_syllabi /data/import/syllabi --term 202702 --owner YOUR-ADMIN-USERNAME --commit
   ```

Options, and the checks that keep private data out, are in
[importing.md](../importing.md). When you're done, delete the copies:
`sudo rm -rf /opt/syllabrary/data/import/syllabi`.

---

## Part 12. Link syllabi from your LMS

There are two ways. Start with the first; it needs nobody else.

1. **Plain links (no setup).** Every section has a permanent address,
   `https://YOUR-ADDRESS/s/TERM-CODE/CRN/`. Faculty find theirs on **My
   syllabi**, with a **Copy** button and instructions, and paste it into
   their course as a web link. It always opens that section's current
   syllabus, or a "not posted yet" page.
2. **LTI 1.3 (with your LMS administrator).** Registering Syllabrary once in
   the LMS gives every course a syllabus link that opens the right syllabus
   automatically, and gives instructors a one-click way into the editor. It
   works with D2L Brightspace, Canvas, Moodle and Blackboard Learn. Sign in
   as administrator, open **LMS setup** in the top menu (`/lti/setup/`), and
   give those values to your LMS administrator. Step-by-step instructions for
   Brightspace, Canvas, Moodle, Blackboard and Sakai, and how to rehearse it against a free public test platform
   first, are in [lms-lti.md](../lms-lti.md).

LTI needs HTTPS, so set it up after Part 6 is working on your real address.

---

## Part 13. Single sign-on (SSO)

Syllabrary can use your single sign-on (SAML 2.0 for Shibboleth/InCommon,
ADFS, Microsoft Entra ID, Okta or Google; or OpenID Connect for Entra ID,
Okta, Google and others), so faculty don't need a Syllabrary password. It is
optional: until it's set up, faculty use the passwords from Part 10 or arrive
from the LMS (Part 12).

Setting it up means sending a request to your institutional identity team, waiting
for their answer, and pasting it into `.env`. Every step, including the
request to copy and send, is in **[single-sign-on.md](../single-sign-on.md)**.
For Microsoft Entra ID (or any OpenID Connect provider), a guided command
asks the few questions, writes the settings and restarts for you:

```
sudo ./syllabrary.sh sso
```

Before you start:

- Make sure instructor emails in Syllabrary (Part 10.1) match institutional email
  addresses: that is how people are matched to their courses.
- Keep your local administrator account from Part 7. It's your way in if
  single sign-on is ever down.
- If your schedule doesn't have every instructor's institutional email (Banner's
  public class search often doesn't), ask IT staff for the **instructor
  directory** at the same time: a table of each instructor's SIS ID, email
  and sign-in ID, best as a read-only database view (or a web address) that
  Syllabrary reads directly. **[instructor-directory.md](../instructor-directory.md)**
  has the request to send, an example Banner view, and the settings. If IT
  can only send a file, it goes in the `data/directory` folder inside the
  Syllabrary folder (`INSTRUCTOR_DIRECTORY_LOCATION=/data/directory/instructors.csv`).
  It is read after every nightly sync (Part 14); test it with
  `sudo ./syllabrary.sh manage sync_directory --check`.

Don't put a single sign-on page in front of the whole site with your web
server: the public library must stay open to students and visitors without
signing in.

---

## Part 14. Schedule nightly backups and syncs

```sh
sudo ./syllabrary.sh schedule-jobs
```

It first asks **where to copy backups offsite** (skip with Enter if IT
already backs up the whole server): a mounted folder such as an SMB share, or
an rclone remote for cloud storage. With it set, every backup is copied there
as it is made, and the Site check page says when a copy fails.

It then asks whether to also sync the course schedule every night. Answer `yes`
once `sudo ./syllabrary.sh sync` works by hand (Part 9.1, 9.2 or 9.3). This
is what keeps the schedule, the instructor directory and the department
table live. Answer `no` only while you are still uploading files by hand
(9.4), and run this again once a connection works.

It also asks how to keep Syllabrary **up to date by itself**, every Sunday
at 3:30 AM:

| Answer | What it installs |
|---|---|
| `all` (the suggestion) | Security patches, fix releases, and new feature releases once they have been out a week and their release notes list no steps to do by hand |
| `fixes` | Security patches and fix releases (1.2.0 to 1.2.1) |
| `security` | Security patches of the version you run (the project rebuilds each release's image every week with the newest operating system and package fixes), never a new version |
| `off` | Nothing; you run `sudo ./syllabrary.sh update` yourself (Part 16) |

Whatever it installs, it backs up first, runs the smoke test, puts the old
version and its data back by itself if the site stops working, and emails
administrators what it did. It never installs a new **major** version (2.0,
3.0) or one whose release notes list steps to do by hand, and it never skips
past one: it emails you to do it (Part 16). The **Updates** line on the
**Site check** page shows the last run and the newest release. More in
[Automatic updates](../operations.md#automatic-updates).

**You should see** `Scheduled (automatic updates: all). The jobs write what
they did to /var/log/syllabrary.log`. The backup runs at 1:30 AM, the audit
clean-up at 1:50 AM, the sync at 2:15 AM and the Sunday update at 3:30 AM,
server time. On the first of each month at 4:40 AM, the newest backup is
restored into a scratch database and checked (`verify-backup`), proving the
backups actually restore; a failed test is emailed.
Run the command again any time to change your answers.

If you said yes to the sync, add `SIS_SYNC_TIME=02:15` to `.env` and run
`sudo ./syllabrary.sh restart`. Then **Schedule sync** in the top menu shows
when the next sync runs, and warns you if one doesn't. Each morning it shows
whether last night's sync worked and what changed.

The audit clean-up removes nothing unless you set `AUDIT_RETENTION_DAYS` in
`.env` (see [Appendix B](#appendix-b-common-settings)); by default the
in-app audit trail is kept forever.

To see what the jobs did:

```sh
sudo tail -n 30 /var/log/syllabrary.log
```

### 14.1 Email alerts when something goes wrong

The jobs above also include an **hourly health check**. It emails your
administrators when a sync or backup fails, the HTTPS certificate is about
to expire, a database update is waiting, or someone changed the audit trail.
(If you scheduled jobs before this version, run
`sudo ./syllabrary.sh schedule-jobs` again to add it.)

It needs email. Using what IT gave you (Part 0.2, item 7), add lines like
these to `.env` (`sudo nano .env`; see [Appendix B](#appendix-b-common-settings)):

```
EMAIL_HOST=smtp-relay.example.edu
EMAIL_PORT=25
DEFAULT_FROM_EMAIL=Syllabus Library <syllabus-noreply@example.edu>
ALERT_EMAILS=webadmin@example.edu
SYLLABRARY_SITE_URL=https://syllabus.example.edu
```

If the relay needs a login (usually port 587), also add
`EMAIL_USE_TLS=true`, `EMAIL_HOST_USER=...` and `EMAIL_HOST_PASSWORD=...`.
Then restart and send yourself a test email:

```sh
sudo ./syllabrary.sh restart
sudo ./syllabrary.sh manage send_test_email you@example.edu
```

**You should see** `Sent to you@example.edu`, and the email arrives within a
few minutes. If not, see [Set up email](../site-health.md#set-up-email) for
what each error means.

Then open **Site check** in Syllabrary's top menu. It shows green, yellow or
red for HTTPS, email, backups, syncs and other settings, each with a link to
how to fix it ([Site check, email and health alerts](../site-health.md)).

---

## Part 15. Backups and restoring

### 15.1 Make a backup now

```sh
sudo ./syllabrary.sh backup
```

**You should see** `Backup saved: /opt/syllabrary/backups/syllabrary-DATE.tar.gz`.

One backup file holds everything: the database (every syllabus and every
past version, settings, templates, logins, faculty CVs and the LTI key), a
copy of your `.env` settings file, and your certificate and theme files. The
newest 14 are kept; older ones are deleted automatically. Because backups
contain passwords and keys, only the administrator can open the folder.

### 15.1a Encrypt your backups (recommended)

Backups hold faculty information and keys, so encrypt them before they
leave the server. If your `.env` already has a `BACKUP_PASSPHRASE_FILE=` line
(`configure` adds one on new installs; check with
`sudo grep BACKUP_PASSPHRASE_FILE /opt/syllabrary/.env`), this is done: just
make sure the passphrase is saved off the server (step 2). Until backups are
encrypted, `backup` prints a large **WARNING: this backup is NOT encrypted**.
Otherwise, do this once:

1. Make a passphrase file that only the administrator can read:

   ```sh
   sudo sh -c 'openssl rand -base64 48 > /opt/syllabrary/backup-passphrase && chmod 600 /opt/syllabrary/backup-passphrase'
   ```

2. Show it and **save it somewhere safe off this server**, such as your
   institution's password manager. Without it, encrypted backups can never
   be restored.

   ```sh
   sudo cat /opt/syllabrary/backup-passphrase
   ```

3. Tell the helper to use it, by adding this line to `/opt/syllabrary/.env`:

   ```
   BACKUP_PASSPHRASE_FILE=/opt/syllabrary/backup-passphrase
   ```

4. Make a backup: `sudo ./syllabrary.sh backup`. **You should see** a file
   name ending in `.tar.gz.enc`.

Restoring works the same way (`sudo ./syllabrary.sh restore backups/syllabrary-DATE.tar.gz.enc`)
as long as the passphrase file is in place. To restore on a new server,
put the saved passphrase in a file there first and add the same line to `.env`.

### 15.2 Keep a copy somewhere else

A backup on the same server is lost if the server is. Do at least one:

- **Best:** set `BACKUP_OFFSITE_DEST` in `.env` (`schedule-jobs` asks for it)
  and every backup copies itself there as it is made — to a mounted folder
  (another disk, an SMB/NFS share your storage team gives you) or an
  [rclone](https://rclone.org) remote for cloud storage, such as Azure Blob
  (`sudo apt install rclone`, `sudo rclone config`, then
  `BACKUP_OFFSITE_DEST=offsite:syllabrary-backups`). The **Site check** page
  and the hourly health alerts say when a copy fails or stops arriving.
- **Or** ask IT to include `/opt/syllabrary/backups/` in the server's
  regular backups.
- **Or** copy one off by hand. On the server:

  ```sh
  sudo cp /opt/syllabrary/backups/syllabrary-DATE.tar.gz ~/
  sudo chown $USER ~/syllabrary-DATE.tar.gz
  ```

  Then on **your computer**:

  ```sh
  scp YOUR-USERNAME@SERVER-NAME-OR-IP:~/syllabrary-DATE.tar.gz .
  ```

  Store it somewhere your institution approves for confidential data, then
  delete the copy in your home folder on the server
  (`rm ~/syllabrary-DATE.tar.gz`).

### 15.3 Restore a backup

This **replaces** everything currently in Syllabrary with the backup. It
first makes a safety backup of the current data.

```sh
sudo ./syllabrary.sh restore
```

With no file named, it lists the backups on the server. Then:

```sh
sudo ./syllabrary.sh restore backups/syllabrary-DATE.tar.gz
```

Type `yes` when asked. **You should see** `Database restored.`,
`Starting Syllabrary...` and then `Syllabrary is running at ...`.

That puts back the database only. To also put back the `data` folder (your
theme, schedule files and certificates) and see the settings saved with the
backup, add `--with-files`:

```sh
sudo ./syllabrary.sh restore backups/syllabrary-DATE.tar.gz --with-files
```

The files from the backup replace the ones in `data` with the same names.
Your current `.env` is never overwritten: the settings from the backup go
into a new file, `.env.from-backup`, next to it. Compare the two:

```sh
sudo diff .env .env.from-backup
```

Lines starting with `<` are in your current settings, lines starting with
`>` are in the backup. Copy over any line you need with
`sudo nano .env`, then run `sudo ./syllabrary.sh restart`. Delete
`.env.from-backup` when you are done (`sudo rm .env.from-backup`): it holds
passwords.

Each backup records which Syllabrary version made it. If that is not the
version this server runs, the restore says so before it starts. A backup from
an older version is fine: Syllabrary updates the database when it starts. For
a backup from a newer version, the message gives the command that switches
this server to that version first.

**Test a restore** before you go live — and keep testing, because a backup
nobody has restored is a hope, not a backup:

```sh
sudo ./syllabrary.sh verify-backup
```

It restores the newest backup into a scratch database (the real one is not
touched), checks what came out, and reports on the **Site check** page.
`schedule-jobs` runs it monthly; a failed test is emailed to administrators.

### 15.4 Move to a new server (or recover from a lost one)

For a planned move (hardware refresh, new VM), the full step-by-step
runbook, tested in the project's CI, is **[server-move.md](server-move.md)**.
The short version:

1. On the new server, follow Parts 1 to 6. Use the same web address.
2. Copy your backup file to the new server's `/opt/syllabrary/backups/`
   folder (`sudo mkdir -p /opt/syllabrary/backups` first). If it is
   encrypted (ends in `.enc`), set up the passphrase file first, as in
   15.1a steps 1 and 3, using the passphrase you saved.
3. Restore the database and the data folder:

   ```sh
   sudo ./syllabrary.sh restore backups/syllabrary-DATE.tar.gz --with-files
   ```

4. Compare the old settings with the new ones, as in 15.3
   (`sudo diff .env .env.from-backup`). Copy `DJANGO_SECRET_KEY` and any
   SIS, sign-in (SSO) and email lines from the old settings into `.env`,
   then run `sudo ./syllabrary.sh restart`. Keep the new server's
   `DATABASE_URL` and `POSTGRES_PASSWORD`.

To look at the settings inside a backup without restoring it:

- A normal backup (`.tar.gz`):

  ```sh
  sudo tar -xzOf backups/syllabrary-DATE.tar.gz ./settings.env
  ```

- An encrypted backup (`.tar.gz.enc`), with the passphrase file in place:

  ```sh
  sudo openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 \
    -pass file:/opt/syllabrary/backup-passphrase \
    -in backups/syllabrary-DATE.tar.gz.enc | tar -xzO ./settings.env
  ```

---

## Part 16. Updating to a new version

With automatic updates on (Part 14), most new versions arrive by
themselves on a Sunday, and you get an email. This part is for a version
the Sunday job left for you (a new major version, or one with steps to do by
hand: the email says which), or for when automatic updates are `security`
or `off`.
If you have a test copy (see [Running Syllabrary](../operations.md)), do
this there first, check it for a day, then do the same on production.

1. Read what changed in the new version on the project's GitHub page
   (**Releases**, or the `CHANGELOG.md` file). The notes say if you must do
   anything by hand.
2. Run:

   ```sh
   cd /opt/syllabrary
   sudo ./syllabrary.sh update
   ```

It does five things, in order:

1. **Backs up** the database, settings and files. If the backup fails, it
   stops and changes nothing.
2. **Switches** to the newest **released** version (the newest version tag,
   such as `v1.2.0`).
3. Downloads that version's published image (or builds it), and the newest
   patch of the database image.
4. **Starts** it, which applies any database changes.
5. Runs the **smoke test**. If the site doesn't pass, it **rolls back by
   itself**: it puts back the old version and the backup from step 1, starts
   it again and checks it.

The site is unavailable for about a minute. **You should see**
`Updated from v1.1.0 to v1.2.0, and every check passed.` (your version
names), after a list of what changed. Finish with `sudo ./syllabrary.sh check`.

If the update rolled back, you see `The update to v1.2.0 failed, and
Syllabrary is back on v1.1.0 with its data as it was.` Nothing is lost. Copy
the log lines it showed into an **Install help** issue (see
[SUPPORT.md](../../SUPPORT.md)).

If no version has been released yet, it says so and follows the newest code
on the main branch instead.

To install one particular version, name it:

```sh
sudo ./syllabrary.sh update --to v1.2.0
```

If you use a theme folder, compare your pages with the new version
afterwards. Keep the server's own operating system patched too: Ubuntu
installs security updates by itself every day (`unattended-upgrades`, on by
default); check it with `systemctl status unattended-upgrades`, and reboot
when `/var/run/reboot-required` exists. See
[Running Syllabrary](../operations.md#keeping-it-patched).

### 16.1 Going back to an earlier version

If you find a problem after an update that passed its checks, undo it:

```sh
cd /opt/syllabrary
sudo ./syllabrary.sh rollback
```

It puts back the version you had before the last update **and** the
database from the backup made just before it, because the new version may
have changed the database. Anything faculty changed since the update is
lost from the site, so it makes a safety backup of the current data first
and asks you to type `yes`. **You should see** `Rolled back: Syllabrary is
on v1.1.0 again, and every check passed.` Then tell whoever looks after
Syllabrary what went wrong. The next `update` takes you to the newest
version again.

To go back further than the last update, do it by hand:

1. Find the backup made before the update you want to undo (the newest file
   from that time). Write its name down now, because step 2 makes another one:

   ```sh
   ls -lt /opt/syllabrary/backups | head
   ```

2. Go back to the old version (replace `v1.1.0` with its name). It warns that
   this is an older version: type `yes`.

   ```sh
   sudo ./syllabrary.sh update --to v1.1.0
   ```

3. Restore the backup from step 1:

   ```sh
   sudo ./syllabrary.sh restore backups/syllabrary-DATE.tar.gz.enc
   ```

4. Check that it works: `sudo ./syllabrary.sh check`.

---

## Part 17. Go-live checklist

Work through this list before announcing the site.

**Security and privacy**

- [ ] The site opens at its real address with a padlock and **no**
      certificate warning (not `test-certificate`).
- [ ] `sudo ./syllabrary.sh check` shows no `PROBLEM` lines.
- [ ] Administrator logins are limited to the people who need them, each
      with a strong password. Chairs are not administrators.
- [ ] Only course schedule data is loaded; no student records.
- [ ] Banner class search use, if any, is approved in writing.
- [ ] The compliance CSV export (it includes instructor emails) stays inside
      the institution.
- [ ] Backups run nightly, are copied off the server, and a restore was
      tested.
- [ ] Weekly security patches are on (Part 14), and someone is subscribed
      to the project's releases and security advisories on GitHub
      (**Watch**, **Custom**, tick **Releases** and **Security alerts**).
- [ ] If you keep a test copy, it is set to `test` (Question 4) and was
      refreshed from production ([Running Syllabrary](../operations.md#refresh-the-test-copy-from-production)).
- [ ] A test email arrived (Part 14.1), and **Site check** in the top menu
      shows nothing red.
- [ ] Your institution's software, security, accessibility and records
      reviews are complete.
- [ ] Once everything works on HTTPS, consider HSTS: in `.env` set
      `DJANGO_HSTS_SECONDS=3600`, restart, and after a week of no problems
      raise it to `31536000`.
- [ ] Server logs (`sudo ./syllabrary.sh logs app`) are kept or forwarded as
      your security office requires; they include the audit trail.

**Content**

- [ ] Site settings: name, title, logo and alt text, color, footer.
- [ ] Template reviewed; approved policy wording added and locked.
- [ ] Colleges, departments, chairs and shared sections entered; **Departments** shows no subject without a department.
- [ ] Current and next term schedules loaded; nightly sync on, if used.
- [ ] Faculty logins created and sent (or LMS sign-in working).
- [ ] Decided whether syllabi need review before publishing, and whether
      faculty CVs are on (both in **Site settings**).
- [ ] A short how-to sent to faculty: print or save your site's one-page
      quick start (**Help** in the menu, then **One-page quick start**), and
      reuse screenshots from the [feature guide](../feature-guide.md).

---

## Part 18. Troubleshooting

**First, always run the check.** Most problems are named there, with the
fix:

```sh
cd /opt/syllabrary
sudo ./syllabrary.sh check
```

To see what a part of Syllabrary has been saying (its log), use one of:

```sh
sudo ./syllabrary.sh logs app
sudo ./syllabrary.sh logs caddy
sudo ./syllabrary.sh logs db
```

**Asking for help?** Collect everything a helper needs into one file:

```sh
sudo ./syllabrary.sh support-bundle
```

It gathers versions, container state, recent logs, health results and your
settings **with every secret removed**, into one `.tar.gz` to attach to a
[GitHub issue](https://github.com/mrothlis/syllabrary/issues). Logs can still
mention names and addresses, so look inside before sending it.

### Running commands

**`sudo: ./syllabrary.sh: command not found`** or **`No such file or
directory`**: you're not in the Syllabrary folder. Run `cd /opt/syllabrary`
and try again.

**`Permission denied`** when running `./syllabrary.sh`: run
`sudo chmod +x /opt/syllabrary/syllabrary.sh`, then try again.

**"This command needs administrator rights"**: type `sudo ` in front of the
command.

**`Could not get lock /var/lib/dpkg/lock-frontend`**: the server is
installing its own updates in the background. Wait 5 minutes and try again.

**`git clone` asks for a username and password**: see the note in
[Part 3](#part-3-download-syllabrary).

### The server can't download anything

`install-docker`, `start` or `update` stops with errors such as `Could not
resolve host`, `Connection timed out`, or `failed to solve ... pip install`:
the server can't reach the internet. Send IT the list of addresses in
[Part 0.2](#02-what-to-ask-your-it-department-for), item 3.

If your institution requires an **outbound web proxy**, give it to Docker. Replace
`PROXY-ADDRESS:PORT` with what IT tells you:

```sh
sudo mkdir -p /etc/systemd/system/docker.service.d
printf '[Service]\nEnvironment="HTTP_PROXY=http://PROXY-ADDRESS:PORT" "HTTPS_PROXY=http://PROXY-ADDRESS:PORT" "NO_PROXY=localhost,127.0.0.1"\n' | sudo tee /etc/systemd/system/docker.service.d/proxy.conf
sudo systemctl daemon-reload
sudo systemctl restart docker
```

### The site won't open in a browser

**"This site can't be reached" or it loads forever**:

1. Run `sudo ./syllabrary.sh check`. If everything is `OK`, Syllabrary is
   fine and the problem is between your browser and the server.
2. Check that the web address points at this server. On your computer, run
   `nslookup syllabus.example.edu` (your address); the IP address it shows
   must be the server's. If not, ask IT to fix the DNS record.
3. Ask IT whether ports 80 and 443 are open to you, both on the internal
   firewall and, if you did Part 2.4, with `sudo ufw status`.

**"Bad Request (400)"**: the address you typed isn't the one in the
settings. Run `sudo ./syllabrary.sh configure`, give the address people
actually use, then `sudo ./syllabrary.sh restart`. To allow a second
address, see `DJANGO_ALLOWED_HOSTS` in [Appendix B](#appendix-b-common-settings).

**"CSRF verification failed" when you sign in or save a form**: the same
cause as above (the address doesn't match the settings), or you opened the
site with `http://` and HTTPS is set to `none` without a proxy in front.
Re-run `configure` with the right address and HTTPS choice, then
`restart`.

**"Your connection is not private" / certificate warnings**:

- With `test-certificate` this is expected.
- With `automatic`, run `sudo ./syllabrary.sh logs caddy` and look for
  `challenge failed` or `could not get certificate`. Let's Encrypt must
  reach your server from the internet on ports 80 and 443 at your web
  address. If your server is reachable only on your internal network, it can't; ask IT for a
  certificate and switch to `own-certificate` (run `configure` again).
  Let's Encrypt also limits how many attempts you get per week, so fix the
  cause before restarting many times.
- With `own-certificate`, check that `certificate.pem` contains the
  intermediate certificates too, and that the certificate is for exactly
  the web address you configured.

**The caddy log says `address already in use`**: another web server
(often Apache or nginx) is already using port 80 or 443. See which:

```sh
sudo ss -ltnp | grep -E ':(80|443) '
```

If it's one you don't need, turn it off (`apache2` or `nginx`):

```sh
sudo systemctl disable --now apache2
sudo ./syllabrary.sh restart
```

If you do need it, choose HTTPS `none` and have that web server pass
requests to Syllabrary ([Appendix C](#c3-an-existing-web-server-or-load-balancer-in-front)).

**The caddy log says `loading certificates` ... `no such file`, or mentions
the private key**: the files in Part 5.1 are missing, misnamed, or the key
has a password. Check `ls -l /opt/syllabrary/data/certs/` shows exactly
`certificate.pem` and `private-key.pem`.

### Syllabrary won't start

**`start` says "Syllabrary did not answer within 3 minutes"**: it prints the
last log lines. Look for:

- `DJANGO_SECRET_KEY` errors: run `sudo ./syllabrary.sh configure` (it
  makes a proper key), then `start`.
- `password authentication failed for user "syllabrary"`: the database
  password in `.env` was changed after the database was created. Put the old
  `.env` back: `configure` saved copies named `.env.backup-DATE`. List them
  with `ls -a /opt/syllabrary`, then
  `sudo cp /opt/syllabrary/.env.backup-DATE /opt/syllabrary/.env` and
  `sudo ./syllabrary.sh restart`.
- `No space left on device`: see [The disk is full](#the-disk-is-full).

**After the server restarted, the site is down**: Docker should start by
itself. Check with `sudo systemctl is-enabled docker` (should say
`enabled`); if not, run `sudo systemctl enable --now docker`, then
`sudo ./syllabrary.sh start`.

### Signing in

**Forgot the administrator password**: set a new one (replace the
username):

```sh
sudo ./syllabrary.sh manage changepassword YOUR-ADMIN-USERNAME
```

**Right password, still can't sign in**: after 10 wrong attempts, sign-in
pauses for that username: 1 minute the first time, then longer each time,
up to 15 minutes. Wait, or end the pause at once (replace `USERNAME`):

```sh
sudo ./syllabrary.sh manage unlock_login USERNAME
```

Restarting Syllabrary does not end a pause.

**A faculty member sees no sections under "Start a syllabus"**: their login
isn't linked to an instructor in the schedule, or the schedule doesn't list
them for that term. Check **Admin, Instructors**.

**Chairs don't see Compliance**: they must be listed as a chair on a
department (**Admin, Departments**) and be signed in, and the department must
not be retired.

**A chair is missing some sections**: those courses are in another department,
or in none. Open **Departments**: place the subject under **Subjects that need
a department**, or move the course to the chair's department.

### Schedule syncs

**`Can't find the schedule file /data/schedule/terms.csv`**: the settings
still say `SIS_ADAPTER=csv`. Connect the SIS instead (Part 9.1 or 9.2), or
put both CSV files in `/opt/syllabrary/data/schedule/` (Part 9.3).

**`The SIS database refused the query`**: the message after it is the
database's own. Common causes are a wrong password, a firewall between the
two servers, or a view name that needs its schema in front (set
`SIS_TERMS_QUERY=SELECT * FROM baninst1.syllabrary_terms` and the same for
`SIS_SECTIONS_QUERY`). **`The database driver ... is not installed`**: add
`DATABASE_DRIVERS=oracle` (or `sqlserver`, `mysql`) to `.env` and restart.

**A Banner sync fails**: read its output. Check `BANNER_SSB_URL` ends in
`/StudentRegistrationSsb`, and that the Browse Classes page opens in a
browser. Banner upgrades can change those pages. The schedule stays as the last good
sync left it; report it on the project's GitHub, ask IT for read-only views
(Part 9.1) for a sturdier connection, and upload CSV files (9.4) only if
something must change before then.

**The nightly jobs didn't run**: `cat /etc/cron.d/syllabrary` shows them;
`sudo tail -n 50 /var/log/syllabrary.log` shows what happened.

### The disk is full

```sh
df -h /
sudo ls -lh /opt/syllabrary/backups
sudo docker system prune -f
```

The last line removes leftover Docker files from old versions (never your
data). You can also lower how many backups are kept (`BACKUP_KEEP` in
[Appendix B](#appendix-b-common-settings)) or ask IT for more disk.

### Getting help

Open an issue on the project's GitHub page. Include the output of
`sudo ./syllabrary.sh check` and the relevant log lines. **Never post your
`.env` file**, passwords, or certificate keys.

---

## Part 19. Removing Syllabrary

To remove a test install or retire the server:

1. Keep a last backup if you might need the data (Part 15).
2. Remove the containers, the database and the scheduled jobs:

   ```sh
   cd /opt/syllabrary
   sudo ./syllabrary.sh uninstall
   ```

   Type `DELETE` when asked.
3. Delete the folder, including its backups:

   ```sh
   cd /
   sudo rm -rf /opt/syllabrary
   ```

4. Optional: remove Docker itself, if nothing else on the server uses it:

   ```sh
   sudo apt purge -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
   sudo rm -rf /var/lib/docker /var/lib/containerd
   ```

5. Ask IT to remove the DNS name, firewall openings and certificate, and to
   retire the server if it was only for Syllabrary.

---

## Appendix A. Try it on your own Windows or Mac computer

This runs Syllabrary on your own computer with **fictional sample data**, so
you can click around before asking IT for anything. Only you can see it.
Don't load real data into it. The demo loads its schedule from sample CSV
files that come with Syllabrary; a real install connects to your SIS instead
(see [Part 9](#part-9-load-your-course-schedule)).

### A.1 Install two programs

1. **Docker Desktop**, from
   [Docker's download page](https://www.docker.com/products/docker-desktop/).
   Run the installer with the suggested options. On Windows, restart when
   asked. Then open Docker Desktop and wait until it says **Engine running**
   (bottom left). Whether Docker Desktop is free for you depends on your
   organization's size and use; read [Docker's license FAQ](https://www.docker.com/pricing/faq/)
   or ask IT whether your institution has a subscription. (No Docker
   Desktop on Windows? Use the
   [Windows PC appendix](windows-iis.md#appendix-try-it-on-a-windows-10-or-11-pc-no-iis-no-docker)
   instead.)
2. **Git** (Windows only; Macs offer to install it the first time you use
   it), from [the Git for Windows download page](https://git-scm.com/download/win).
   Accept the suggested options.

### A.2 On Windows (PowerShell)

Open **Windows PowerShell** from the Start menu and run these one at a time:

```powershell
cd $HOME\Documents
git clone https://github.com/mrothlis/syllabrary.git
cd $HOME\Documents\syllabrary
Copy-Item .env.example .env
(Get-Content .env) -replace '^DJANGO_SECRET_KEY=.*', ('DJANGO_SECRET_KEY=' + [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')) | Set-Content .env
docker compose up -d --build
```

The last command takes 3 to 10 minutes the first time. Then load the sample
data and logins:

```powershell
cd $HOME\Documents\syllabrary
docker compose exec app python manage.py setup_demo
```

**You should see** a list of usernames and passwords (an admin and some
sample instructors). They are shown **once**; copy them. Open
<http://localhost:8000> in your browser.

If another program already uses port 8000, add the line
`APP_PORT=127.0.0.1:8001` to `.env` and run `docker compose up -d` again;
then open <http://localhost:8001>.

### A.3 On a Mac (Terminal)

```sh
cd ~/Documents
git clone https://github.com/mrothlis/syllabrary.git
cd ~/Documents/syllabrary
cp .env.example .env
sed -i '' "s/^DJANGO_SECRET_KEY=.*/DJANGO_SECRET_KEY=$(openssl rand -hex 32)/" .env
docker compose up -d --build
docker compose exec app python manage.py setup_demo
```

Copy the usernames and passwords it prints, then open
<http://localhost:8000>.

### A.4 Stopping, starting and removing

From the `syllabrary` folder (`cd $HOME\Documents\syllabrary` on Windows,
`cd ~/Documents/syllabrary` on a Mac):

| To | Run |
|---|---|
| Stop it (data is kept) | `docker compose down` |
| Start it again | `docker compose up -d` |
| Delete everything and start over | `docker compose down -v` |

To remove it completely, run `docker compose down -v --rmi local`, then
delete the `syllabrary` folder.

---

## Appendix B. Common settings

These are the settings most institutions change. **Every** setting, including
logging, sessions, security headers and all the single sign-on options, is
in the [settings reference](../admin-reference.md#4-settings-reference), and
[`.env.example`](https://github.com/mrothlis/syllabrary/blob/main/.env.example)
lists each one with a short note.

Settings live in `/opt/syllabrary/.env`. `configure` writes the first group
for you. To change any setting:

```sh
sudo nano /opt/syllabrary/.env
```

Change the value after the `=` (no spaces around it), save with **Ctrl+O**,
**Enter**, **Ctrl+X**, then apply it:

```sh
sudo ./syllabrary.sh restart
```

A line that starts with `#` is a note and is ignored. To add a setting that
isn't in the file, add a new line `NAME=value`.

### Web address and HTTPS (written by `configure`)

| Setting | What it means |
|---|---|
| `SITE_ADDRESS` | The web address, such as `syllabus.example.edu`, or `localhost` for a test on the server. |
| `DJANGO_ALLOWED_HOSTS` | Every address the site answers to, separated by commas. To accept a second name (say `syllabi.example.edu`), add it here and to the next line too. Keep `localhost,127.0.0.1` at the end: the check uses them. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | The same addresses with `https://` in front, separated by commas. Forms are only accepted from these. |
| `DJANGO_BEHIND_HTTPS_PROXY` | `true` when HTTPS is handled in front of the app (Caddy or your own web server). Makes sign-in cookies HTTPS-only. |
| `DJANGO_SSL_REDIRECT` | `true` sends anyone who uses `http://` to `https://`. |
| `DJANGO_HSTS_SECONDS` | Not set at first. Tells browsers to always use HTTPS for this many seconds. Add it only when HTTPS works fully: start with `3600`, later `31536000`. |
| `LOG_FORMAT` | Not set at first (plain text). `json` writes one JSON object per log line, for your security office's log system. |
| `AUDIT_RETENTION_DAYS` | Not set at first (keep the in-app audit trail forever). A number of days, such as `2557` (seven years), to let the nightly clean-up remove older audit events. Ask your records office what period applies. |
| `COMPOSE_PROFILES` | `https` runs the Caddy HTTPS container; empty means no Caddy. |
| `HTTPS_MODE` | Which Caddy setup to use: `automatic`, `own-certificate` or `test-certificate`. |
| `APP_PORT` | Where the app itself listens on the server. `127.0.0.1:8000` (only this server; normal). `0.0.0.0:8000` lets another computer's web server reach it ([Appendix C](#c3-an-existing-web-server-or-load-balancer-in-front)). |

### Security (written by `configure`; don't change)

| Setting | What it means |
|---|---|
| `DJANGO_SECRET_KEY` | A random secret that protects sign-ins. Never share it. Changing it signs everyone out. Syllabrary refuses to start if it's missing, short, or the example value. |
| `DJANGO_DEBUG` | Always `false` on a server. `true` shows internal details to visitors. |
| `POSTGRES_PASSWORD` | The database password. Set once when the database is first created; **changing it later breaks the connection**. |
| `DATABASE_URL` | How the app finds the database. Contains the same password. To use a database run by IT instead, see [Appendix C](#c1-a-database-run-by-your-it-department). |

### Institution

| Setting | What it means |
|---|---|
| `TIME_ZONE` | Your institution's time zone, such as `America/New_York`. Used for dates and times shown on the site. |
| `SYLLABRARY_ENVIRONMENT` | `production`, `test` or `development` (Question 4). Test and development copies show a banner on every page, ask search engines not to list the site, and mark their emails. |
| `SYLLABRARY_IMAGE` | Where released images come from: `ghcr.io/mrothlis/syllabrary`, written by `configure`. Leave it empty (`SYLLABRARY_IMAGE=`) to build the image on this server instead. The published image has the PostgreSQL driver only, so with `DATABASE_DRIVERS` set the image is always built here. |
| `SYLLABRARY_INSTITUTION_NAME` | Your institution's name, such as `Example University`, shown on every page. It is used only while the site still says "Your Institution"; after that, change it in the admin under **Site settings**. |

### Course schedule

| Setting | Default | What it means |
|---|---|---|
| `SIS_ADAPTER` | `csv` | Where the schedule comes from: `sql` (read-only views of your SIS; recommended), `banner_ssb` (Banner 9 class search), or `csv` (files; the fallback, and where a new install starts). `ethos` is planned. |
| `SIS_DATABASE_URL` | none | For `sql`: the read-only database account from IT, such as `oracle://syllabrary_ro:PASSWORD@db.example.edu:1521/PROD`. Secret. |
| `SIS_TERMS_QUERY`, `SIS_SECTIONS_QUERY` | `SELECT * FROM syllabrary_terms`, `SELECT * FROM syllabrary_sections` | For `sql`: only if IT's views have other names or need their schema in front. |
| `SIS_CSV_DIR` | `/data/schedule` | For `csv`: the folder with `terms.csv` and `sections.csv`, as the app sees it. `/data/schedule` is `/opt/syllabrary/data/schedule` on the server. `configure` sets it; the app itself has no default. |
| `SIS_SYNC_TERMS` | none | Term codes, separated by commas, that the sync updates when run without `--term`, for example `202702,202708`. Empty: every term in the views or CSV files, or for Banner every term that has not ended. |
| `BANNER_SSB_URL` | none | For `banner_ssb`: the address ending in `/StudentRegistrationSsb`. |
| `BANNER_SSB_DELAY` | `1.0` | Seconds to wait between requests to Banner. Raise it if Banner's team asks. |
| `BANNER_SSB_DESCRIPTIONS` | `false` | `true` also copies each course's catalog description. |
| `BANNER_SSB_OUTCOMES` | `false` | `true` also copies each course's learning outcomes, so new syllabi start with them filled in. |
| `SIS_DESCRIPTION_REFRESH_DAYS` | `30` | Re-check a course's description after this many days. |
| `SIS_DESCRIPTION_REFRESH_PER_RUN` | `50` | How many older descriptions to re-check per sync. |

### Sign-in, backups and look

| Setting | Default | What it means |
|---|---|---|
| `LOGIN_MAX_FAILURES` | `10` | Wrong passwords allowed for a username before sign-in pauses. |
| `LOGIN_MAX_FAILURES_PER_IP` | `50` | Wrong passwords allowed from one network address, for any usernames, before sign-in from there pauses. |
| `LOGIN_LOCKOUT_MINUTES` | `15` | The longest pause. Pauses start at 1 minute and double each time. |
| `TRUSTED_PROXY_COUNT` | `1` | How many proxies stand in front of the app. Leave at `1` with the bundled Caddy; `2` if Caddy is itself behind a load balancer. |
| `SSO_PROTOCOL`, `LOCAL_LOGIN` and other `SSO_*` | (off) | Single sign-on. Every setting is explained in [single-sign-on.md](../single-sign-on.md#every-sso-setting). |
| `BACKUP_KEEP` | `14` | How many backups `syllabrary.sh backup` keeps. |
| `EMAIL_HOST`, `EMAIL_PORT`, `DEFAULT_FROM_EMAIL` | none, `25`, none | Your institution's mail relay and the approved sender address ([Part 14.1](#141-email-alerts-when-something-goes-wrong)). |
| `ALERT_EMAILS` | the superusers | Who gets health alerts, comma-separated. |
| `SYLLABRARY_SITE_URL` | none | Your site's address, for links in alerts and the certificate check. |
| `BACKUP_MAX_AGE_HOURS`, `CERT_WARN_DAYS` | `26`, `21` | When health alerts warn about an old backup or an expiring certificate ([all settings](../site-health.md#settings)). |
| `BACKUP_PASSPHRASE_FILE` | made by `configure` on new installs | The file with the passphrase that encrypts backups ([Part 15](#151a-encrypt-your-backups-recommended)). |
| `THEME_DIR` | none | Set to `/data/theme` to use page overrides from `/opt/syllabrary/data/theme` ([theme folder](../admin-reference.md#deeper-changes-with-a-theme-folder)). |

Branding, templates, departments, review before publishing and faculty CVs
are set in the admin, not here.

---

## Appendix C. Other kinds of setup

The main guide is the path the project tests. These variations are for IT
staff who already run these things.

### C.1 A database run by your IT department

Syllabrary works with PostgreSQL (14 or newer), Microsoft SQL Server (2019
or newer, and Azure SQL) and MySQL (8.0.11 or newer) or MariaDB. Ask for an
empty database and a login that owns it, then follow
[Databases](databases.md) to set `DATABASE_URL` (and, for SQL Server or
MySQL, `DATABASE_DRIVERS`) in `.env`, and restart. The bundled `db`
container still runs but is no longer used. Backups: use your IT department's database
backups; `syllabrary.sh backup` and `restore` only work with the bundled
database.

### C.2 Windows Server, the cloud, or Linux without Docker

Each has its own guide; see [all the ways to install](../INSTALL.md).

### C.3 An existing web server or load balancer in front

If HTTPS is handled by your own nginx, Apache, IIS, F5 or cloud load
balancer, run `configure` with HTTPS `none`:

- If that web server is **on the same server**, answer `no` to "another
  computer". Point it at `http://127.0.0.1:8000`.
- If it is **on another computer**, answer `yes`. The app then listens on
  port 8000 of this server; allow that port **only** from the web server's
  address (for example `sudo ufw allow from WEB-SERVER-IP to any port 8000`)
  and point it at `http://THIS-SERVER:8000`.

Either way it must send the original `Host` header and
`X-Forwarded-Proto: https`, and allow uploads of at least 25 MB. An nginx
example is in the [administration reference](../admin-reference.md#the-https-proxy).

> Docker publishes ports itself, so a `ufw` rule doesn't limit a port that
> Docker opens to everyone. With `APP_PORT=0.0.0.0:8000`, use the network
> firewall (ask IT) or a cloud security group to limit port 8000 to the web
> server.

### C.4 Kubernetes and other container platforms

Build the image from the `Dockerfile` and pass the settings as environment
variables. See [Your own container platform, in the administration reference](../admin-reference.md#option-b-your-own-container-platform).

---

## Appendix D. Command cheat sheet

Run all of these from `/opt/syllabrary` (type `cd /opt/syllabrary` first).

| To | Run |
|---|---|
| See every command | `sudo ./syllabrary.sh help` |
| Check everything | `sudo ./syllabrary.sh check` |
| Start / stop / restart | `sudo ./syllabrary.sh start` / `stop` / `restart` |
| See whether each part is running | `sudo ./syllabrary.sh status` |
| See recent log lines | `sudo ./syllabrary.sh logs app` (or `caddy`, `db`) |
| Change setup answers | `sudo ./syllabrary.sh configure` |
| Add an administrator | `sudo ./syllabrary.sh create-admin` |
| Reset a password | `sudo ./syllabrary.sh manage changepassword USERNAME` |
| List the SIS's terms | `sudo ./syllabrary.sh sync --list-terms` |
| Load the schedule now | `sudo ./syllabrary.sh sync` (add `--term CODE` to limit it) |
| Back up now | `sudo ./syllabrary.sh backup` |
| Restore | `sudo ./syllabrary.sh restore backups/FILE.tar.gz` |
| Nightly jobs (and the hourly health check and Sunday patches) | `sudo ./syllabrary.sh schedule-jobs` |
| Send a test email | `sudo ./syllabrary.sh manage send_test_email you@example.edu` |
| Check health now (no email) | `sudo ./syllabrary.sh manage check_health --no-email` |
| Update to the newest version (rolls back by itself if it fails) | `sudo ./syllabrary.sh update` |
| Install this version's newest security patches now | `sudo ./syllabrary.sh update --patches-only` |
| Undo the last update | `sudo ./syllabrary.sh rollback` |
| Check that the site works (pages, database, security headers) | `sudo ./syllabrary.sh smoke-test` |
| Make this copy a safe test site, after restoring production's backup on it | `sudo ./syllabrary.sh manage prepare_test_copy` |
| Load fictional demo data (tests only) | `sudo ./syllabrary.sh demo` |
| Remove | `sudo ./syllabrary.sh uninstall` |
