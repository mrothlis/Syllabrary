# Install Syllabrary on Google Cloud

There are two good ways to run Syllabrary on Google Cloud.

| Way | Choose it when | Guide |
|---|---|---|
| **A Compute Engine virtual machine** running Ubuntu | You want the most tested path, with built-in backups, checks and updates | Create the VM below, then follow the [Linux server with Docker](linux-docker.md) guide |
| **Cloud Run** with Cloud SQL for PostgreSQL | You'd rather not manage a server: Google runs the app and the database | [This guide, from step 1](#1-before-you-start) |

> **Testing status.** The Cloud Run steps use Google's documented commands,
> and the Syllabrary container is tested the way Cloud Run runs it (port from
> `PORT`, settings only from the environment, database elsewhere). The
> commands have **not yet been run on a real Google Cloud project**. Try them
> in a test project first and report anything that differs on the project's
> GitHub page.

Google charges for what these create. Check the
[Google Cloud pricing calculator](https://cloud.google.com/products/calculator)
and your institution's approval process for cloud services first.

## The virtual machine way

1. In the [Google Cloud console](https://console.cloud.google.com), open
   **Compute Engine, VM instances**, then **Create instance**.
2. **Machine type**: `e2-medium` (2 vCPU, 4 GB) is plenty. **Boot disk**:
   Ubuntu 24.04 LTS, 40 GB. **Firewall**: tick **Allow HTTP traffic** and
   **Allow HTTPS traffic**.
3. After it's created, note its **External IP**, and ask IT to point your
   web address at it. (Reserve the address under **VPC network, IP
   addresses** so it never changes.)
4. Connect with the **SSH** button next to the VM (it opens a terminal in your
   browser), and follow the [Linux server with Docker](linux-docker.md)
   guide from Part 2.

## 1. Before you start

You need a Google Cloud **project** with billing turned on, where you have
the **Owner** or **Editor** role (ask IT). Every command runs in **Cloud
Shell**, a terminal in your browser, so nothing is installed on your
computer.

## 2. Open Cloud Shell and choose names

1. Open the [Google Cloud console](https://console.cloud.google.com) and pick
   your project at the top.
2. Choose **Activate Cloud Shell** (the `>_` button, top right).
3. Paste these lines and press **Enter**. Change `us-east1` to the region
   your IT department uses, and `America/New_York` to your time zone.

   ```bash
   PROJECT=$(gcloud config get-value project)
   REGION=us-east1
   TZ_NAME=America/New_York
   DB_PASSWORD=$(openssl rand -hex 16)
   ADMIN_USER=itadmin
   ADMIN_PASSWORD=$(openssl rand -base64 18)
   echo "Project: $PROJECT"
   echo "Admin login: $ADMIN_USER / $ADMIN_PASSWORD"
   ```

   **Copy the admin login somewhere safe now.** If Cloud Shell closes before
   you finish, run these lines again, except the two `PASSWORD` lines (the
   passwords are already stored, in step 4).

## 3. Turn on the services and create the database

```bash
gcloud services enable run.googleapis.com sqladmin.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com cloudscheduler.googleapis.com
gcloud sql instances create syllabrary-db --database-version=POSTGRES_17 \
  --edition=ENTERPRISE --tier=db-g1-small --region=$REGION \
  --backup --backup-start-time=06:00
gcloud sql databases create syllabrary --instance=syllabrary-db
gcloud sql users create syllabrary --instance=syllabrary-db --password=$DB_PASSWORD
```

Creating the database takes 5 to 15 minutes. **You should see** `Created
[...syllabrary-db]` and then the database and user created, with no
`ERROR`. (`db-g1-small` is a small shared-core size, enough to start; you
can make it bigger later in the console.)

## 4. Store the secrets

```bash
CONNECTION=$(gcloud sql instances describe syllabrary-db --format='value(connectionName)')
printf 'postgres://syllabrary:%s@%%2Fcloudsql%%2F%s/syllabrary' "$DB_PASSWORD" "$CONNECTION" | \
  gcloud secrets create syllabrary-database-url --data-file=-
openssl rand -hex 32 | tr -d '\n' | gcloud secrets create syllabrary-secret-key --data-file=-
printf '%s' "$ADMIN_PASSWORD" | gcloud secrets create syllabrary-admin-password --data-file=-
SA=$(gcloud projects describe $PROJECT --format='value(projectNumber)')-compute@developer.gserviceaccount.com
for s in syllabrary-database-url syllabrary-secret-key syllabrary-admin-password; do
  gcloud secrets add-iam-policy-binding $s --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor >/dev/null
done
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/cloudsql.client >/dev/null
echo done
```

**You should see** three `Created version [1]` lines and `done`. The
database address uses the Cloud SQL connector's private path
(`/cloudsql/...`), written in URL form; don't change it.

## 5. Build and start Syllabrary

```bash
git clone https://github.com/mrothlis/syllabrary.git
cd syllabrary
gcloud run deploy syllabrary --source . --region=$REGION --allow-unauthenticated \
  --add-cloudsql-instances=$CONNECTION --min-instances=0 --max-instances=1 --memory=1Gi \
  --set-secrets=DATABASE_URL=syllabrary-database-url:latest,DJANGO_SECRET_KEY=syllabrary-secret-key:latest,DJANGO_SUPERUSER_PASSWORD=syllabrary-admin-password:latest \
  --set-env-vars=DJANGO_SUPERUSER_USERNAME=$ADMIN_USER,DJANGO_BEHIND_HTTPS_PROXY=true,DJANGO_SSL_REDIRECT=true,TIME_ZONE=$TZ_NAME,DJANGO_ALLOWED_HOSTS=localhost
```

If it asks to create an Artifact Registry repository, answer `Y`. Google
builds Syllabrary from the project's `Dockerfile` (3 to 8 minutes), then
starts it. **You should see** `Service URL: https://syllabrary-...run.app`.

Now tell Syllabrary its own address:

```bash
URL=$(gcloud run services describe syllabrary --region=$REGION --format='value(status.url)')
HOST=${URL#https://}
gcloud run services update syllabrary --region=$REGION \
  --update-env-vars=DJANGO_ALLOWED_HOSTS=$HOST,DJANGO_CSRF_TRUSTED_ORIGINS=$URL
echo "Syllabrary: $URL"
```

Open that address: **you should see** the Syllabrary home page with a
padlock. Open it followed by `/healthz`: **you should see** `ok`. Sign in at
the address followed by `/admin/` with the admin login from step 2.

Then stop handing the admin password to the app (it's no longer needed):

```bash
gcloud run services update syllabrary --region=$REGION --remove-secrets=DJANGO_SUPERUSER_PASSWORD
```

> `--max-instances=1` keeps one copy running at a time, which is plenty for
> a syllabus library and keeps database changes on updates simple. With
> `--min-instances=0` the first visit after a quiet spell takes a few extra
> seconds; set `--min-instances=1` to avoid that (it costs more).

## 6. Use your own web address

Ask whoever runs your institution DNS and web services which they prefer:

- **Cloud Run domain mapping**: in the console, open Cloud Run, then
  **Manage custom domains**, and follow the steps (available in some
  regions). Google issues the certificate.
- **A Google Cloud load balancer** with a managed certificate, in front of
  Cloud Run (works everywhere; your IT department may already have one).

Then add the address to Syllabrary's settings:

```bash
gcloud run services update syllabrary --region=$REGION \
  --update-env-vars="^|^DJANGO_ALLOWED_HOSTS=syllabus.example.edu,$HOST|DJANGO_CSRF_TRUSTED_ORIGINS=https://syllabus.example.edu,$URL"
```

(The `^|^` at the start tells `gcloud` that `|` separates the settings, so
the commas stay inside each value.)

## 7. Set it up for your institution

Follow **[Set up Syllabrary for your institution](set-up.md)** (skip its step 1:
your admin login exists). Where it says `python manage.py`, see
[Running a command](#running-a-command); to change a setting:

```bash
gcloud run services update syllabrary --region=$REGION --update-env-vars=SETTING=value
```

For a secret value (such as the SSO client secret), store it in Secret
Manager as in step 4 and add it with `--update-secrets=SETTING=secret-name:latest`.

### Running a command

Cloud Run has no terminal, so commands run as a **job**: a one-time copy of
Syllabrary that runs one command and stops. Create the job once:

```bash
IMAGE=$(gcloud run services describe syllabrary --region=$REGION --format='value(spec.template.spec.containers[0].image)')
gcloud run jobs create syllabrary-manage --image=$IMAGE --region=$REGION \
  --set-cloudsql-instances=$CONNECTION --task-timeout=2h --max-retries=0 \
  --set-secrets=DATABASE_URL=syllabrary-database-url:latest,DJANGO_SECRET_KEY=syllabrary-secret-key:latest \
  --set-env-vars=TIME_ZONE=$TZ_NAME --args=python,manage.py,check
```

Then run any command, with its words separated by commas:

```bash
gcloud run jobs execute syllabrary-manage --region=$REGION --wait --args=python,manage.py,sync_sis,--list-terms
```

Its output is in the job's log: open the link the command prints, or in the
console open Cloud Run, **Jobs**, **syllabrary-manage**, **Logs**. Commands
that ask questions (such as `createsuperuser`) can't run this way; use the
`DJANGO_SUPERUSER_USERNAME` and `DJANGO_SUPERUSER_PASSWORD` settings instead
(step 5). If you set Banner or other settings on the service, add them to
the job too (`gcloud run jobs update syllabrary-manage --update-env-vars=...`).

## 8. Nightly schedule sync

Once the sync works with [Running a command](#running-a-command), run it
every night at 2:15 AM:

```bash
gcloud scheduler jobs create http syllabrary-nightly-sync --location=$REGION \
  --schedule="15 2 * * *" --time-zone=$TZ_NAME \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/syllabrary-manage:run" \
  --http-method=POST --oauth-service-account-email=$SA \
  --message-body='{"overrides":{"containerOverrides":[{"args":["python","manage.py","sync_sis"]}]}}'
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/run.invoker >/dev/null
```

**Connect the schedule live.** This platform has no folder for nightly
files, so the schedule should come straight from your SIS: read-only views
(`SIS_ADAPTER=sql`, with `SIS_DATABASE_URL` stored as a secret like
`DATABASE_URL`; for Banner, build the image with
`--build-arg DATABASE_DRIVERS=oracle`) or Banner 9 class search. Set them on
the app and on this job, as in [Set it up for your institution](#7-set-it-up-for-your-institution) (`gcloud run services update` and `gcloud run jobs update syllabrary-manage`). The
steps are in [Load your course schedule](set-up.md#3-load-your-course-schedule).
Uploading CSV files in the browser is the fallback, for a pilot or a one-off
fix.

The same job also reads the [instructor directory](../instructor-directory.md)
and the [department table](../departments.md), if you set them up. On this
platform, ask IT for them as an `https://` web address or a read-only database
view rather than a file, since the app has no folder IT can drop files into.

## 9. Backups

Cloud SQL backs up the database every day (`--backup` above) and keeps seven
by default. To restore, open the instance in the console, then **Backups**,
and choose **Restore** on one. Keep a copy of the passwords from step 2 in
your institution's password vault.

## 9a. Security settings for this setup

Most of the hardening is already in place:

- **Encrypted data.** Google encrypts the Cloud SQL database and its backups
  at rest, and the app reaches it through the Cloud SQL connector, which
  encrypts the connection.
- **The app runs as an ordinary user** inside its container, not as an
  administrator.
- **Logs.** Everything Syllabrary writes, including its audit trail
  (sign-ins, publishing, admin changes), goes to **Cloud Logging**. In the
  console open **Cloud Run, syllabrary, Logs**. Your security office can
  forward those logs to their log system with a log sink. For one JSON
  object per line, add `LOG_FORMAT=json`:

  ```bash
  gcloud run services update syllabrary --region=$REGION --update-env-vars=LOG_FORMAT=json
  ```

- **Secrets** live in Secret Manager (step 4), not in the image.

Two steps to do yourself once everything works over HTTPS:

1. **HSTS**, so browsers refuse plain HTTP to this address. Start small, then
   raise it to `31536000` (a year) after a week with no problems:

   ```bash
   gcloud run services update syllabrary --region=$REGION --update-env-vars=DJANGO_HSTS_SECONDS=3600
   ```

2. **Audit retention** (only if your institution sets one). Syllabrary keeps
   its in-app audit trail forever unless you say otherwise. To keep, for
   example, seven years, set the period and add a nightly clean-up beside the
   sync (step 8):

   ```bash
   gcloud run services update syllabrary --region=$REGION --update-env-vars=AUDIT_RETENTION_DAYS=2557
   gcloud scheduler jobs create http syllabrary-audit-cleanup --location=$REGION \
     --schedule="50 1 * * *" --time-zone=$TZ_NAME \
     --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/syllabrary-manage:run" \
     --http-method=POST --oauth-service-account-email=$SA \
     --message-body='{"overrides":{"containerOverrides":[{"args":["python","manage.py","prune_audit_log","--days","2557"]}]}}'
   ```

To check that nobody altered the audit trail directly in the database, run
`python manage.py verify_audit_log` with
[Running a command](#running-a-command). **You should see** `OK: ... chain
intact.` in the job's logs.

## 9b. Email and health alerts

Syllabrary can email your administrators when a sync fails, the HTTPS
certificate is about to expire, a database update is waiting, or the audit
trail was changed ([Site check, email and health alerts](../site-health.md)).

Ask IT for a mail relay that accepts **port 587 with a login** (cloud
platforms block port 25): your mail relay, Microsoft 365 or Google
Workspace SMTP relay, Amazon SES or similar, plus an approved sender
address. The request to copy is in [Set up email](../site-health.md#set-up-email).
Your database's own backups cover the data, so health checks shouldn't
expect Syllabrary backups: that's `BACKUP_MAX_AGE_HOURS=0` below.

Store the relay's password, then give the settings to the app and to the
`syllabrary-manage` job (change the values to yours):

```bash
printf '%s' 'the-password-IT-gave-you' | gcloud secrets create syllabrary-email-password --data-file=-
gcloud secrets add-iam-policy-binding syllabrary-email-password --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor >/dev/null
EMAIL_VARS=EMAIL_HOST=smtp.example.edu,EMAIL_PORT=587,EMAIL_USE_TLS=true,EMAIL_HOST_USER=svc-syllabus,DEFAULT_FROM_EMAIL=syllabus-noreply@example.edu,ALERT_EMAILS=webadmin@example.edu,SYLLABRARY_SITE_URL=https://syllabus.example.edu,BACKUP_MAX_AGE_HOURS=0
gcloud run services update syllabrary --region=$REGION --update-env-vars=$EMAIL_VARS --update-secrets=EMAIL_HOST_PASSWORD=syllabrary-email-password:latest
gcloud run jobs update syllabrary-manage --region=$REGION --update-env-vars=$EMAIL_VARS --update-secrets=EMAIL_HOST_PASSWORD=syllabrary-email-password:latest
```

Send yourself a test email:

```bash
gcloud run jobs execute syllabrary-manage --region=$REGION --wait --args=python,manage.py,send_test_email,you@example.edu
```

**You should see** `Sent to you@example.edu` in the job's log. Then run the
health check every hour:

```bash
gcloud scheduler jobs create http syllabrary-health --location=$REGION \
  --schedule="5 * * * *" --time-zone=$TZ_NAME \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/syllabrary-manage:run" \
  --http-method=POST --oauth-service-account-email=$SA \
  --message-body='{"overrides":{"containerOverrides":[{"args":["python","manage.py","check_health"]}]}}'
```

Then open **Site check** in Syllabrary's top menu and fix anything red.

## 10. Updating

In Cloud Shell, from the `syllabrary` folder:

```bash
git pull
gcloud run deploy syllabrary --source . --region=$REGION
IMAGE=$(gcloud run services describe syllabrary --region=$REGION --format='value(spec.template.spec.containers[0].image)')
gcloud run jobs update syllabrary-manage --region=$REGION --image=$IMAGE
```

Your settings are kept. Database changes apply when the new version starts.
`git pull` follows the newest code; to stay on released versions, use
`git fetch --tags` and `git checkout vX.Y.Z` instead. Each deploy builds a
fresh image with the newest operating system fixes, so redeploying the same
version monthly also patches it.

Cloud Run can't run images straight from GitHub's registry, where the
project publishes its signed release images ([Releases](../releases.md)). To
use them anyway, create an Artifact Registry *remote repository* that mirrors
`https://ghcr.io` and deploy `REGION-docker.pkg.dev/PROJECT/REPO/mrothlis/syllabrary:0.9.1`
from it; otherwise keep building from source as above.

**Going back.** Cloud Run keeps each earlier version as a *revision*:
`gcloud run revisions list --service=syllabrary --region=$REGION` shows them,
and `gcloud run services update-traffic syllabrary --region=$REGION --to-revisions=REVISION=100`
sends everyone back to one. If the new version changed the database, also
restore the database to just before the update (Cloud SQL point-in-time
recovery). Try each update on a test copy first
([Running Syllabrary](../operations.md)).

## Troubleshooting

| Problem | What to do |
|---|---|
| See Syllabrary's log | Console: Cloud Run, **syllabrary**, **Logs**. Or `gcloud run services logs read syllabrary --region=$REGION --limit=50` |
| "Bad Request (400)" | `DJANGO_ALLOWED_HOSTS` doesn't include the address you used (step 5 or 6). |
| `healthz` says `database unavailable`, or the log says `could not connect` | Check the service has the Cloud SQL connection (`--add-cloudsql-instances`) and that the service account has **Cloud SQL Client** (step 4). |
| Deploy fails with a permission error | Your account needs Owner or Editor; Cloud Build's service account may also need **Cloud Run Admin** (the error names it). Ask IT. |
| A command was "not found" | Make sure every word of the command is separated by commas in `--args`. |

## Removing it

This deletes the service, jobs, schedule, secrets and the database:

```bash
gcloud scheduler jobs delete syllabrary-nightly-sync --location=$REGION --quiet
gcloud scheduler jobs delete syllabrary-health --location=$REGION --quiet
gcloud run jobs delete syllabrary-manage --region=$REGION --quiet
gcloud run services delete syllabrary --region=$REGION --quiet
gcloud secrets delete syllabrary-database-url --quiet
gcloud secrets delete syllabrary-secret-key --quiet
gcloud secrets delete syllabrary-admin-password --quiet
gcloud secrets delete syllabrary-email-password --quiet
gcloud sql instances delete syllabrary-db --quiet
```
