# Install Syllabrary on Microsoft Azure

There are three good ways to run Syllabrary in Azure.

| Way | Choose it when | Guide |
|---|---|---|
| **One click: Deploy to Azure** | You have no server to give it and no one to run one: Azure runs the app, the database, the backups and the weekly patches. About 15 minutes in the portal, no commands | [The one-click way](#the-one-click-way), below |
| **An Azure virtual machine** running Ubuntu | You want the most tested path, with built-in backups, checks and automatic updates | Create the VM below, then follow the [Linux server with Docker](linux-docker.md) guide |
| **Azure Container Apps, step by step** with Azure Database for PostgreSQL | You want to see and choose each piece, or build the image yourself | [This guide, from step 1](#1-before-you-start) |

> **Testing status.** The Container Apps steps use Azure's documented
> commands, and the Syllabrary container they deploy is tested the way
> Container Apps runs it (settings only from the environment, the database
> elsewhere, health check at `/healthz`). The commands have **not yet been
> run on a real Azure account**. Try them in a test subscription first and
> report anything that differs on the project's GitHub page.

Azure charges for what these create (the database, the app, the container
registry). Check the [Azure pricing calculator](https://azure.microsoft.com/pricing/calculator/)
and your institution's approval process for cloud services first.

## The one-click way

[![Deploy to Azure](https://aka.ms/deploytoazurebutton)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fmrothlis%2FSyllabrary%2Fmain%2Fdeploy%2Fazure%2Fazuredeploy.json)

The button opens a form in the Azure portal, filled in from the project's
template ([deploy/azure/azuredeploy.json](https://github.com/mrothlis/Syllabrary/blob/main/deploy/azure/azuredeploy.json)).
It creates, in one resource group:

| What | Why | Who looks after it |
|---|---|---|
| Azure Container Apps: the **syllabrary** app | Runs the release's published, signed image, with HTTPS and an address like `syllabrary.<random>.<region>.azurecontainerapps.io` | Azure (patching the platform, restarting it if it stops) |
| Azure Database for PostgreSQL (Burstable B1ms, 32 GB) | All of Syllabrary's data | Azure: daily backups kept 35 days, patches, encryption at rest |
| Scheduled jobs: **health** (hourly), **audit-cleanup** (nightly), **sync** (nightly, if turned on), **patches** (Sundays) | Health alerts by email, audit retention, the schedule sync, and restarting on the newest build of the version (operating system and security fixes) | Azure runs them; failures show in the health alerts |
| A Log Analytics workspace (90 days) | Every log line, including the audit trail | Azure |

**What it costs.** Azure charges for the database, the app (running all the
time), the jobs and the logs. The template uses the smallest sizes that fit
a typical college. Price them for your region in the
[Azure pricing calculator](https://azure.microsoft.com/pricing/calculator/)
before you start, and check your institution's approval process for cloud
services.

> **Testing status.** The template is checked in CI for consistency, and the
> container it runs is tested the way Container Apps runs it. It has **not
> yet been deployed on a real Azure subscription**. Try it in a test
> subscription or resource group first, and report anything that differs on
> the project's GitHub page.

### Before you start

- An Azure subscription where you may create resources, and a **resource
  group** for Syllabrary (ask IT). You need **Contributor** on it. For the
  weekly **patches** job you also need **Owner** or **User Access
  Administrator**, because the template gives that job permission to restart
  the app (and nothing else). If you only have Contributor, set **Weekly
  Security Patches** to `false` and see [Updating](#10-updating).
- An email address for the first administrator. Optionally, a mail relay
  that accepts port 587 with a login (ask IT; cloud platforms block port 25).

### Steps

1. Choose the **Deploy to Azure** button above and sign in.
2. Choose your **subscription** and **resource group**, and the **region**.
3. Fill in **Admin Email** and **Admin Password** (at least 12 characters;
   keep it in your password manager). Change **Time Zone** to yours. Leave
   **Database Password** and **Secret Key** as they are: they are made up for
   you and stored only in Azure.
4. Optional: fill in the **Email** fields now, or set up email later on the
   **Connections** page in Syllabrary.
5. Choose **Review + create**, then **Create**. It takes 10 to 15 minutes.
   **You should see** "Your deployment is complete".
6. Choose **Outputs** on the left. Open the **adminUrl** address and sign in
   with **itadmin** (or the username you chose) and your password. The first
   time, it asks you to **set up two-factor sign-in** with an app on your
   phone, and gives you recovery codes to save.
7. Follow **[Set up Syllabrary for your institution](set-up.md)** (skip its
   step 1: your admin login exists). For commands and settings, see
   [Running a command](#running-a-command) and
   [Changing a setting](#changing-a-setting); the resource group is the one
   you chose, and the app is called `syllabrary`.
8. Once the course schedule loads by hand, turn on the nightly sync: deploy
   the template again into the same resource group with **Nightly Schedule
   Sync** set to `true`, and **the same Database Password and Secret Key**
   (copy them from the app's **Secrets** page first; new ones would sign
   everyone out and change the database password). Or create the job as in
   [step 8 below](#8-nightly-schedule-sync).

Your own web address works as in [step 6 below](#6-use-your-own-web-address).
Removing it all is [deleting the resource group](#removing-it).

### Updating the one-click install

- **Security patches** arrive by themselves: every Sunday at 8:30 AM UTC the
  **patches** job restarts Syllabrary on the newest weekly build of its
  version.
- **A new version**: in Cloud Shell, name it (see the project's
  **Releases** page), and the same for each job:

  ```bash
  RG=your-resource-group
  IMAGE=ghcr.io/mrothlis/syllabrary:0.9.2-alpha   # the release you want
  az containerapp update --name syllabrary --resource-group $RG --image $IMAGE
  for job in syllabrary-health syllabrary-audit-cleanup syllabrary-sync; do
    az containerapp job update --name $job --resource-group $RG --image $IMAGE 2>/dev/null || true
  done
  ```

  Database changes apply when it starts. To go back, see
  [Updating](#10-updating).

## The virtual machine way

1. In the [Azure portal](https://portal.azure.com), choose **Create a
   resource**, then **Virtual machine**.
2. **Image**: Ubuntu Server 24.04 LTS. **Size**: one with 2 vCPUs and 4 GiB
   or 8 GiB of memory (a B2s or B2ms is plenty). **Authentication**: SSH
   public key or password, as your IT department prefers.
3. **Inbound ports**: allow **HTTP (80)**, **HTTPS (443)** and **SSH (22)**.
   Then, under **Networking** after it's created, limit SSH to your
   office's address.
4. After it's created, open the VM's page and note its **Public IP
   address**. Ask IT to point your web address at it (or, under
   **Configuration**, set a **DNS name label** to get an address like
   `syllabrary-example.eastus.cloudapp.azure.com`).
5. Follow the [Linux server with Docker](linux-docker.md) guide from Part 1,
   using that address. Choose HTTPS `automatic` in Part 5.

For a database run by Azure instead of on the VM, create an Azure Database
for PostgreSQL (step 3 below) and see
[Databases](databases.md#postgresql).

## 1. Before you start

You need:

- An Azure **subscription** where you may create resources (ask IT; many
  institutions have one for departments), and the **Contributor** role on it or
  on a resource group.
- Nothing installed on your computer: every command runs in **Azure Cloud
  Shell**, a command window in your browser.

## 2. Open Cloud Shell and choose names

1. Sign in to the [Azure portal](https://portal.azure.com).
2. Choose the **Cloud Shell** button (a `>_` symbol) at the top of the page.
   If asked, choose **Bash**, and **No storage account required** (or let it
   create one).
3. Paste these lines and press **Enter**. Change `eastus` to the Azure
   region your IT department uses, and `America/New_York` to your time zone.
   The others are made up for you, with random parts where Azure needs
   unique names.

   ```bash
   RG=syllabrary
   LOCATION=eastus
   TZ_NAME=America/New_York
   SUFFIX=$RANDOM$RANDOM
   DB_SERVER=syllabrary-db-$SUFFIX
   ACR=syllabrary$SUFFIX
   DB_PASSWORD=$(openssl rand -hex 16)
   SECRET_KEY=$(openssl rand -hex 32)
   ADMIN_USER=itadmin
   ADMIN_PASSWORD=$(openssl rand -base64 18)
   echo "Admin login: $ADMIN_USER / $ADMIN_PASSWORD"
   ```

   **Copy the admin login it prints somewhere safe now.** These names only
   last while this Cloud Shell window is open. If it closes before you
   finish, see [If Cloud Shell closed](#if-cloud-shell-closed).

## 3. Create the database

```bash
az group create --name $RG --location $LOCATION
az postgres flexible-server create --resource-group $RG --name $DB_SERVER --location $LOCATION \
  --admin-user syllabrary --admin-password $DB_PASSWORD --version 16 \
  --tier Burstable --sku-name Standard_B1ms --storage-size 32 \
  --backup-retention 14 --public-access 0.0.0.0 --high-availability Disabled --yes
az postgres flexible-server db create --resource-group $RG --server-name $DB_SERVER --database-name syllabrary
```

This takes 5 to 10 minutes. **You should see** JSON text ending with the
database's details and no `ERROR` line. `--public-access 0.0.0.0` lets
services inside Azure (only) connect, which includes other Azure customers'
servers: the long random password is then the only lock on the database.
That is how the one-click template starts too, so it works in any
subscription. For a production site, ask your Azure administrator to put
the database and the app in the same virtual network (the flexible server's
*private access* mode) and remove this rule.

> **Using Azure SQL Database instead?** Create it in the portal (an empty
> database and a SQL login), write its address as in
> [Databases](databases.md#microsoft-sql-server-and-azure-sql), and in step 4
> add `--build-arg DATABASE_DRIVERS=sqlserver` to the `az acr build` line.

## 4. Build Syllabrary in Azure

```bash
git clone https://github.com/mrothlis/syllabrary.git
cd syllabrary
az acr create --resource-group $RG --name $ACR --sku Basic --admin-enabled true
TAG=$(date +%Y%m%d%H%M)
az acr build --registry $ACR --image syllabrary:$TAG .
```

`az acr build` sends the code to Azure, which builds it from the project's
`Dockerfile` (no Docker needed on your side). It takes 3 to 6 minutes. **You
should see** `Run ID: ... was successful`.

## 5. Start it

```bash
az containerapp env create --name syllabrary-env --resource-group $RG --location $LOCATION
DATABASE_URL="postgres://syllabrary:$DB_PASSWORD@$DB_SERVER.postgres.database.azure.com:5432/syllabrary?sslmode=require"
az containerapp create --name syllabrary --resource-group $RG --environment syllabrary-env \
  --image $ACR.azurecr.io/syllabrary:$TAG --registry-server $ACR.azurecr.io \
  --target-port 8000 --ingress external --min-replicas 1 --max-replicas 1 \
  --cpu 1 --memory 2Gi \
  --secrets django-secret-key=$SECRET_KEY database-url="$DATABASE_URL" admin-password="$ADMIN_PASSWORD" \
  --env-vars DJANGO_SECRET_KEY=secretref:django-secret-key DATABASE_URL=secretref:database-url \
    DJANGO_SUPERUSER_USERNAME=$ADMIN_USER DJANGO_SUPERUSER_PASSWORD=secretref:admin-password \
    DJANGO_BEHIND_HTTPS_PROXY=true DJANGO_SSL_REDIRECT=true TIME_ZONE=$TZ_NAME \
    DJANGO_ALLOWED_HOSTS=localhost
```

Now tell Syllabrary its own address:

```bash
FQDN=$(az containerapp show --name syllabrary --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)
az containerapp update --name syllabrary --resource-group $RG \
  --set-env-vars DJANGO_ALLOWED_HOSTS=$FQDN DJANGO_CSRF_TRUSTED_ORIGINS=https://$FQDN
echo "Syllabrary: https://$FQDN"
```

**You should see** an address like
`https://syllabrary.happyhill-1234abcd.eastus.azurecontainerapps.io`. Open
it: **you should see** the Syllabrary home page, with a padlock (Azure
provides HTTPS). Open that address followed by `/healthz`; **you should
see** `ok`.

Sign in at the address followed by `/admin/` with the admin login from
step 2. Then remove the admin password from the settings; it's no longer
needed:

```bash
az containerapp update --name syllabrary --resource-group $RG --remove-env-vars DJANGO_SUPERUSER_PASSWORD
```

Syllabrary creates the database tables and loads the starter syllabus
template each time it starts, only if they're missing.

## 6. Use your own web address

1. In the portal, open the **syllabrary** container app, then **Custom
   domains**, **Add custom domain**, with **Managed certificate**.
2. Enter your address (such as `syllabus.example.edu`). Azure shows two DNS
   records (a CNAME and a TXT record); ask whoever runs your institution DNS to
   add them, then choose **Validate** and **Add**. Azure issues and renews
   the certificate.
3. Tell Syllabrary the new address (keep the Azure one too):

   ```bash
   az containerapp update --name syllabrary --resource-group $RG \
     --set-env-vars DJANGO_ALLOWED_HOSTS=syllabus.example.edu,$FQDN DJANGO_CSRF_TRUSTED_ORIGINS=https://syllabus.example.edu,https://$FQDN
   ```

## 7. Set it up for your institution

Follow **[Set up Syllabrary for your institution](set-up.md)** (skip its step 1:
your admin login exists). Where it says `python manage.py`, see
[Running a command](#running-a-command); where it says to change a
setting, see [Changing a setting](#changing-a-setting).

### Running a command

```bash
az containerapp exec --name syllabrary --resource-group $RG --command "python manage.py sync_sis --list-terms"
```

Put the whole command in the quotes. Commands that ask questions (such as
`createsuperuser`) work too: answer them in Cloud Shell.

### Changing a setting

```bash
az containerapp update --name syllabrary --resource-group $RG --set-env-vars SETTING=value
```

For a secret value (passwords, the SSO client secret), store it as a secret
and point the setting at it:

```bash
az containerapp secret set --name syllabrary --resource-group $RG --secrets sso-client-secret=THE-SECRET
az containerapp update --name syllabrary --resource-group $RG --set-env-vars SSO_OIDC_CLIENT_SECRET=secretref:sso-client-secret
```

Each update restarts Syllabrary with the new settings (about a minute).

## 8. Nightly schedule sync

Once `python manage.py sync_sis` works with
[Running a command](#running-a-command), add a job that runs it every night
(the time is in UTC: `15 7 * * *` is 2:15 AM Eastern Standard Time):

```bash
IMAGE=$(az containerapp show --name syllabrary --resource-group $RG --query "properties.template.containers[0].image" -o tsv)
az containerapp job create --name syllabrary-sync --resource-group $RG --environment syllabrary-env \
  --trigger-type Schedule --cron-expression "15 7 * * *" --replica-timeout 7200 \
  --image $IMAGE --registry-server $ACR.azurecr.io --cpu 0.5 --memory 1Gi \
  --secrets django-secret-key=$SECRET_KEY database-url="$DATABASE_URL" \
  --env-vars DJANGO_SECRET_KEY=secretref:django-secret-key DATABASE_URL=secretref:database-url TIME_ZONE=$TZ_NAME \
  --args python manage.py sync_sis
```

**Connect the schedule live.** This platform has no folder for nightly
files, so the schedule should come straight from your SIS: read-only views
(`SIS_ADAPTER=sql`, with `SIS_DATABASE_URL` stored as a secret like
`DATABASE_URL`; for Banner, build the image with
`--build-arg DATABASE_DRIVERS=oracle`) or Banner 9 class search. Set them on
the app as in [Changing a setting](#changing-a-setting), and on this job as
below. The
steps are in [Load your course schedule](set-up.md#3-load-your-course-schedule).
Uploading CSV files in the browser is the fallback, for a pilot or a one-off
fix.

Give the job the same schedule settings as the app: for read-only views,
`SIS_ADAPTER=sql` and `SIS_DATABASE_URL` (add it to `--secrets` like
`database-url`, and to `--env-vars` as a `secretref:`); for Banner, the
Banner settings from [set-up.md](set-up.md#banner-9-public-class-search).

The same job also reads the [instructor directory](../instructor-directory.md)
and the [department table](../departments.md), if you set them up. On this
platform, ask IT for them as an `https://` web address or a read-only database
view rather than a file, since the app has no folder IT can drop files into.

## 9. Backups

Azure backs up the database every day and keeps 14 days (`--backup-retention
14` above; up to 35). To restore, open the database server in the portal and
choose **Restore**, which creates a copy at the time you pick; then point
`DATABASE_URL` at the copy. Keep a copy of your secrets (step 2) in your
institution's password vault.

## 9a. Security settings for this setup

Most of the hardening is already in place:

- **Encrypted data.** Azure encrypts the database and its backups at rest,
  and the `sslmode=require` in step 5 encrypts the connection to it.
- **The app runs as an ordinary user** inside its container, not as an
  administrator.
- **Logs.** Everything Syllabrary writes, including its audit trail
  (sign-ins, publishing, admin changes), goes to the Log Analytics workspace
  that `az containerapp env create` set up. Open the container app in the
  portal, then **Monitoring, Logs**. Your security office can forward that
  workspace to their log system. For one JSON object per line, add
  `LOG_FORMAT=json` ([Changing a setting](#changing-a-setting)).
- **Secrets** live in the container app's secret store, not in the image.

Two steps to do yourself once everything works over HTTPS:

1. **HSTS**, so browsers refuse plain HTTP to this address. Start small, then
   raise it to `31536000` (a year) after a week with no problems:

   ```bash
   az containerapp update --name syllabrary --resource-group $RG --set-env-vars DJANGO_HSTS_SECONDS=3600
   ```

2. **Audit retention** (only if your institution sets one). Syllabrary keeps
   its in-app audit trail forever unless you say otherwise. To keep, for
   example, seven years, set the period on the app and add a nightly
   clean-up job beside the sync job (`50 6 * * *` is 1:50 AM Eastern
   Standard Time):

   ```bash
   az containerapp update --name syllabrary --resource-group $RG --set-env-vars AUDIT_RETENTION_DAYS=2557
   IMAGE=$(az containerapp show --name syllabrary --resource-group $RG --query "properties.template.containers[0].image" -o tsv)
   az containerapp job create --name syllabrary-audit-cleanup --resource-group $RG --environment syllabrary-env \
     --trigger-type Schedule --cron-expression "50 6 * * *" --replica-timeout 1800 \
     --image $IMAGE --registry-server $ACR.azurecr.io --cpu 0.5 --memory 1Gi \
     --secrets django-secret-key=$SECRET_KEY database-url="$DATABASE_URL" \
     --env-vars DJANGO_SECRET_KEY=secretref:django-secret-key DATABASE_URL=secretref:database-url AUDIT_RETENTION_DAYS=2557 \
     --args python manage.py prune_audit_log
   ```

To check that nobody altered the audit trail directly in the database, run
`python manage.py verify_audit_log` the same way as any other command
([Running a command](#running-a-command)). **You should see** `OK: ... chain
intact.`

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

Put the relay's details in these variables (change the values to yours):

```bash
EMAIL_VARS="EMAIL_HOST=smtp.example.edu EMAIL_PORT=587 EMAIL_USE_TLS=true EMAIL_HOST_USER=svc-syllabus DEFAULT_FROM_EMAIL=syllabus-noreply@example.edu ALERT_EMAILS=webadmin@example.edu SYLLABRARY_SITE_URL=https://syllabus.example.edu BACKUP_MAX_AGE_HOURS=0"
EMAIL_PASSWORD='the-password-IT-gave-you'
```

Give them to the app, with the password as a secret:

```bash
az containerapp secret set --name syllabrary --resource-group $RG --secrets email-password="$EMAIL_PASSWORD"
az containerapp update --name syllabrary --resource-group $RG --set-env-vars $EMAIL_VARS EMAIL_HOST_PASSWORD=secretref:email-password
```

Then add the hourly health check job (`5 * * * *` is five past every hour):

```bash
IMAGE=$(az containerapp show --name syllabrary --resource-group $RG --query "properties.template.containers[0].image" -o tsv)
az containerapp job create --name syllabrary-health --resource-group $RG --environment syllabrary-env \
  --trigger-type Schedule --cron-expression "5 * * * *" --replica-timeout 900 \
  --image $IMAGE --registry-server $ACR.azurecr.io --cpu 0.5 --memory 1Gi \
  --secrets django-secret-key=$SECRET_KEY database-url="$DATABASE_URL" email-password="$EMAIL_PASSWORD" \
  --env-vars DJANGO_SECRET_KEY=secretref:django-secret-key DATABASE_URL=secretref:database-url \
    EMAIL_HOST_PASSWORD=secretref:email-password TIME_ZONE=$TZ_NAME $EMAIL_VARS \
  --args python manage.py check_health
```

Send yourself a test email:

```bash
az containerapp exec --name syllabrary --resource-group $RG --command "python manage.py send_test_email you@example.edu"
```

**You should see** `Sent to you@example.edu`. Then open **Site check** in
Syllabrary's top menu and fix anything red.

## 10. Updating

In Cloud Shell, from the `syllabrary` folder (run step 2's lines again first
if Cloud Shell was closed, keeping the same `RG` and `ACR`):

```bash
git pull
TAG=$(date +%Y%m%d%H%M)
az acr build --registry $ACR --image syllabrary:$TAG .
az containerapp update --name syllabrary --resource-group $RG --image $ACR.azurecr.io/syllabrary:$TAG
az containerapp job update --name syllabrary-sync --resource-group $RG --image $ACR.azurecr.io/syllabrary:$TAG
az containerapp job update --name syllabrary-health --resource-group $RG --image $ACR.azurecr.io/syllabrary:$TAG
```

Database changes apply when the new version starts. (Skip the job lines for
jobs you didn't create.) `git pull` follows the newest code; to stay on
released versions, use `git fetch --tags` and `git checkout vX.Y.Z` instead.

**Or use the published image (no build).** Each release has a signed,
scanned image that the project tests before publishing it, rebuilt every
week with the newest operating system fixes ([Releases](../releases.md)).
Container Apps can run it straight from GitHub's registry; name the version
you want:

```bash
IMAGE=ghcr.io/mrothlis/syllabrary:0.9.1   # the release you want
az containerapp update --name syllabrary --resource-group $RG --image $IMAGE
```

Run the same line again each month (or after a security advisory) to pick up
that week's rebuild. Do the same for the jobs.

**Going back.** Container Apps keeps each earlier version as a *revision*:
`az containerapp revision list --name syllabrary --resource-group $RG -o table`
shows them, and `az containerapp update ... --image` with the previous image
puts it back. If the new version changed the database, also restore the
database to just before the update: Azure Database for PostgreSQL keeps
point-in-time backups (**Backup and restore** in the portal). Try each update
on a test copy first ([Running Syllabrary](../operations.md)).

## If Cloud Shell closed

The values from step 2 are gone, but everything you created stays. Set the
names again from what exists:

```bash
RG=syllabrary
ACR=$(az acr list --resource-group $RG --query "[0].name" -o tsv)
DB_SERVER=$(az postgres flexible-server list --resource-group $RG --query "[0].name" -o tsv)
FQDN=$(az containerapp show --name syllabrary --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)
```

`SECRET_KEY` and `DATABASE_URL` are stored in the container app's secrets:
`az containerapp secret show --name syllabrary --resource-group $RG --secret-name database-url`.

## Troubleshooting

| Problem | What to do |
|---|---|
| See Syllabrary's log | `az containerapp logs show --name syllabrary --resource-group $RG --tail 50` |
| `AADSTS50158` or a sign-in error in Cloud Shell | Run `az login --scope https://graph.microsoft.com//.default`, then the command again. |
| A name is already taken | `DB_SERVER` and `ACR` must be unique in all of Azure. Set `SUFFIX` again and redo from that step. |
| "Bad Request (400)" | `DJANGO_ALLOWED_HOSTS` doesn't include the address you used (step 5 or 6). |
| `healthz` says `database unavailable`, or the log says `could not connect` | Check `DATABASE_URL` (step 5) and that the database server's **Networking** page allows "Azure services". |
| Log says `DJANGO_SECRET_KEY` | A secret is missing; repeat the `az containerapp create` line's `--secrets` with `az containerapp secret set`. |

## Removing it

This deletes everything created above, including the database:

```bash
az group delete --name syllabrary --yes
```
