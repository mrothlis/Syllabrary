# Install Syllabrary on Amazon Web Services (AWS)

There are two ways to run Syllabrary on AWS. **Most institutions should use the
first.**

| Way | Choose it when | Guide |
|---|---|---|
| **A Lightsail or EC2 virtual machine** running Ubuntu (recommended) | Almost always. It is the most tested path, with built-in backups, checks and updates, and the lowest cost | Create the VM below, then follow the [Linux server with Docker](linux-docker.md) guide |
| **ECS Express Mode** with RDS for PostgreSQL | Your AWS team already runs containers on ECS and wants Syllabrary the same way | [This guide, from step 1](#1-before-you-start) |

> **Testing status.** The virtual machine way *is* the Linux guide, which the
> project tests start to finish. The ECS Express Mode steps follow AWS's
> documented commands, and the Syllabrary container is tested the way ECS
> runs it (settings only from the environment, database elsewhere, health
> check at `/healthz`). The ECS commands have **not yet been run on a real
> AWS account**. Try them in a test account first and report anything that
> differs on the project's GitHub page.
>
> (AWS App Runner, which used to be the simplest container option, no longer
> accepts new customers. ECS Express Mode replaces it.)

AWS charges for what these create. Check the
[AWS pricing calculator](https://calculator.aws/) and your institution's
approval process for cloud services first.

## The virtual machine way

### Option 1: Lightsail (simplest)

1. Sign in to the [Lightsail console](https://lightsail.aws.amazon.com) and
   choose **Create instance**.
2. **Platform**: Linux/Unix. **Blueprint**: **OS Only**, then
   **Ubuntu 24.04 LTS**. **Plan**: the one with **4 GB** memory (2 GB works for
   a small pilot).
3. Name it `syllabrary` and choose **Create instance**.
4. Open the instance, then the **Networking** tab:
   - Under **IPv4 Firewall**, choose **Add rule**, pick **HTTPS**, and save
     (HTTP and SSH are already there).
   - Choose **Attach static IP** so the address never changes. Note the
     address and ask IT to point your web address at it.
5. Choose **Connect using SSH** (it opens a terminal in your browser) and
   follow the [Linux server with Docker](linux-docker.md) guide from Part 2.

### Option 2: EC2

1. In the [EC2 console](https://console.aws.amazon.com/ec2/), choose
   **Launch instance**.
2. **Name**: `syllabrary`. **Image**: **Ubuntu Server 24.04 LTS**.
   **Instance type**: `t3.medium` (2 vCPU, 4 GB). **Key pair**: create or pick
   one your IT department manages.
3. **Network settings**: tick **Allow SSH traffic** (from your institutional network
   only, if IT can tell you its range), **Allow HTTPS traffic** and **Allow
   HTTP traffic**.
4. **Storage**: 40 GB. Choose **Launch instance**.
5. Under **Elastic IPs**, allocate one and associate it with the instance so
   the address never changes. Ask IT to point your web address at it.
6. Select the instance, choose **Connect**, then **EC2 Instance Connect**, and
   follow the [Linux server with Docker](linux-docker.md) guide from Part 2.

> **Want AWS to run the database?** The Linux guide includes PostgreSQL on
> the same server, which is simplest. To use **Amazon RDS for PostgreSQL**
> instead, create it in the same VPC, allow port 5432 from the server's
> security group, and follow
> [Databases: PostgreSQL run by IT or a cloud provider](databases.md#postgresql).

## 1. Before you start

ECS Express Mode runs the Syllabrary container for you and gives it an HTTPS
address with a load balancer. You need:

- An AWS account where you can create IAM roles, ECR repositories, RDS
  databases and ECS services (ask IT for **AdministratorAccess** in a test
  account, or the specific permissions).
- An account whose **default VPC** still exists, with public subnets in at
  least two availability zones. (Ask IT if you're not sure; if your institution
  uses its own VPC, IT will need to adapt the network steps.)

Every command runs in **AWS CloudShell**, a terminal in your browser, so
nothing is installed on your computer.

## 2. Open CloudShell and choose names

1. Sign in to the [AWS console](https://console.aws.amazon.com) and pick your
   region at the top right (for example, **US East (N. Virginia)**).
2. Choose the **CloudShell** icon (`>_`) in the top bar.
3. Paste these lines and press **Enter**. Change `America/New_York` to your
   time zone.

   ```bash
   REGION=$(aws configure get region || echo $AWS_REGION)
   ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
   TZ_NAME=America/New_York
   DB_PASSWORD=$(openssl rand -hex 16)
   ADMIN_USER=itadmin
   ADMIN_PASSWORD=$(openssl rand -base64 18)
   echo "Account $ACCOUNT in $REGION"
   echo "Admin login: $ADMIN_USER / $ADMIN_PASSWORD"
   ```

   **Copy the admin login somewhere safe now.** If CloudShell closes before
   you finish, see [If CloudShell closed](#if-cloudshell-closed).

## 3. Create the database

```bash
aws rds create-db-instance --db-instance-identifier syllabrary-db \
  --engine postgres --db-instance-class db.t4g.micro --allocated-storage 20 \
  --master-username syllabrary --master-user-password "$DB_PASSWORD" \
  --db-name syllabrary --backup-retention-period 7 --no-publicly-accessible \
  --storage-encrypted >/dev/null
aws rds wait db-instance-available --db-instance-identifier syllabrary-db
DB_HOST=$(aws rds describe-db-instances --db-instance-identifier syllabrary-db \
  --query 'DBInstances[0].Endpoint.Address' --output text)
echo "Database: $DB_HOST"
```

The `wait` line takes 5 to 15 minutes and prints nothing. **You should see**
`Database: syllabrary-db....rds.amazonaws.com`. (`db.t4g.micro` is the
smallest size, enough to start; you can change it later in the RDS console.)

## 4. Store the secrets

```bash
for pair in "database-url=postgres://syllabrary:$DB_PASSWORD@$DB_HOST:5432/syllabrary" \
            "secret-key=$(openssl rand -hex 32)" \
            "admin-password=$ADMIN_PASSWORD"; do
  aws secretsmanager create-secret --name "syllabrary/${pair%%=*}" \
    --secret-string "${pair#*=}" --query ARN --output text
done
```

**You should see** three lines starting `arn:aws:secretsmanager:`.

## 5. Create the two roles ECS needs

These are the standard roles from AWS's ECS Express Mode guide, plus
permission to read the three secrets. If your account already has them, the
`create-role` lines say `EntityAlreadyExists`; that's fine.

```bash
aws iam create-role --role-name ecsTaskExecutionRole --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ecs-tasks.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
aws iam attach-role-policy --role-name ecsTaskExecutionRole \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy
aws iam put-role-policy --role-name ecsTaskExecutionRole --policy-name syllabrary-secrets \
  --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"secretsmanager:GetSecretValue\",\"Resource\":\"arn:aws:secretsmanager:$REGION:$ACCOUNT:secret:syllabrary/*\"}]}"
aws iam create-role --role-name ecsInfrastructureRoleForExpressServices --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ecs.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
aws iam attach-role-policy --role-name ecsInfrastructureRoleForExpressServices \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSInfrastructureRoleforExpressGatewayServices
echo done
```

## 6. Build Syllabrary into your account

ECS runs a prebuilt container image, so build one and store it in Amazon ECR:

```bash
git clone https://github.com/mrothlis/syllabrary.git
cd syllabrary
aws ecr create-repository --repository-name syllabrary >/dev/null
IMAGE=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com/syllabrary:latest
aws ecr get-login-password | docker login --username AWS --password-stdin ${IMAGE%%/*}
docker build -t $IMAGE . && docker push $IMAGE
```

The build takes 3 to 8 minutes. **You should see** `Login Succeeded` and,
at the end, a line with `latest: digest: sha256:...`.

## 7. Start it

```bash
SECRET_ARNS=$(for n in database-url secret-key admin-password email-password; do
  aws secretsmanager describe-secret --secret-id syllabrary/$n --query ARN --output text; done)
read DB_ARN KEY_ARN ADMIN_ARN <<< $(echo $SECRET_ARNS)
aws ecs create-express-gateway-service --service-name syllabrary \
  --execution-role-arn arn:aws:iam::$ACCOUNT:role/ecsTaskExecutionRole \
  --infrastructure-role-arn arn:aws:iam::$ACCOUNT:role/ecsInfrastructureRoleForExpressServices \
  --health-check-path /healthz \
  --scaling-target '{"minTaskCount":1,"maxTaskCount":1}' \
  --primary-container "{\"image\":\"$IMAGE\",\"containerPort\":8000,
    \"environment\":[{\"name\":\"DJANGO_SUPERUSER_USERNAME\",\"value\":\"$ADMIN_USER\"},
      {\"name\":\"DJANGO_BEHIND_HTTPS_PROXY\",\"value\":\"true\"},
      {\"name\":\"DJANGO_SSL_REDIRECT\",\"value\":\"true\"},
      {\"name\":\"DJANGO_ALLOWED_HOSTS\",\"value\":\"syllabrary.ecs.$REGION.on.aws\"},
      {\"name\":\"DJANGO_CSRF_TRUSTED_ORIGINS\",\"value\":\"https://syllabrary.ecs.$REGION.on.aws\"},
      {\"name\":\"TIME_ZONE\",\"value\":\"$TZ_NAME\"},
      {\"name\":\"WEB_CONCURRENCY\",\"value\":\"2\"}],
    \"secrets\":[{\"name\":\"DATABASE_URL\",\"valueFrom\":\"$DB_ARN\"},
      {\"name\":\"DJANGO_SECRET_KEY\",\"valueFrom\":\"$KEY_ARN\"},
      {\"name\":\"DJANGO_SUPERUSER_PASSWORD\",\"valueFrom\":\"$ADMIN_ARN\"}]}" \
  --monitor-resources
```

AWS creates the load balancer, certificate and service, and shows progress
(5 to 10 minutes). Press **Ctrl+C** once it says the service is active.

**Now let the app reach the database.** ECS made a security group for the
app; allow it into the database's security group:

```bash
APP_SG=$(aws ecs describe-services --cluster default --services syllabrary \
  --query 'services[0].networkConfiguration.awsvpcConfiguration.securityGroups[0]' --output text)
DB_SG=$(aws rds describe-db-instances --db-instance-identifier syllabrary-db \
  --query 'DBInstances[0].VpcSecurityGroups[0].VpcSecurityGroupId' --output text)
aws ec2 authorize-security-group-ingress --group-id $DB_SG --protocol tcp --port 5432 \
  --source-group $APP_SG >/dev/null && echo "database reachable"
echo "Syllabrary: https://syllabrary.ecs.$REGION.on.aws/"
```

Until this rule exists the app can't start (it restarts on its own every
minute or so), so give it 2 to 3 minutes after this. Then open the address:
**you should see** the Syllabrary home page with a padlock. Open it followed
by `/healthz`: **you should see** `ok`. Sign in at the address followed by
`/admin/` with the admin login from step 2.

> If the address differs, find the real one in the ECS console under
> **Clusters, default, Services, syllabrary**, or with
> `aws ecs describe-express-gateway-service --service-arn <the service ARN>`,
> and put it in the two `DJANGO_..._HOSTS`/`ORIGINS` settings (see
> [Changing a setting](#changing-a-setting)).

`maxTaskCount` 1 keeps one copy running, which is plenty for a syllabus
library and keeps database changes on updates simple.

## 8. Use your own web address

Ask whoever runs your institution DNS to point your address (for example
`syllabus.example.edu`) at the load balancer, and request a certificate for
it in **AWS Certificate Manager** that IT adds to the load balancer's HTTPS
listener. Your AWS or network team will know which they prefer. Then add the
address to the `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`
settings, separated from the existing value by a comma.

## 9. Set it up for your institution

Follow **[Set up Syllabrary for your institution](set-up.md)** (skip its step 1:
your admin login exists). Where it says `python manage.py`, see
[Running a command](#running-a-command).

### Changing a setting

In the ECS console open **Clusters, default, Services, syllabrary**, then
**Update**, and change the environment variables of the container. Put
secret values (such as an SSO client secret) in Secrets Manager under
`syllabrary/` and add them as a secret, not plain text. Saving starts a new
copy with the new settings.

### Running a command

ECS has no terminal for the app, so commands run as a **one-off task**: a
copy of Syllabrary that runs one command and stops. Set this up once per
CloudShell session:

```bash
TD=$(aws ecs describe-services --cluster default --services syllabrary \
  --query 'services[0].taskDefinition' --output text)
NET=$(aws ecs describe-services --cluster default --services syllabrary \
  --query 'services[0].networkConfiguration' --output json)
CONTAINER=$(aws ecs describe-task-definition --task-definition $TD \
  --query 'taskDefinition.containerDefinitions[0].name' --output text)
manage() {
  args=$(printf '"%s",' python manage.py "$@"); args="[${args%,}]"
  aws ecs run-task --cluster default --launch-type FARGATE --task-definition $TD \
    --network-configuration "$NET" \
    --overrides "{\"containerOverrides\":[{\"name\":\"$CONTAINER\",\"command\":$args}]}" \
    --query 'tasks[0].taskArn' --output text
}
```

Then run any command, for example:

```bash
manage sync_sis --list-terms
```

It prints the task's ID. Its output is in the log: in the ECS console open
**Clusters, default, Tasks**, choose **Stopped** to see finished ones, open
the task, then **Logs**. Commands that ask questions (such as
`createsuperuser`) can't run this way; use the `DJANGO_SUPERUSER_USERNAME`
and `DJANGO_SUPERUSER_PASSWORD` settings instead (step 7).

## 10. Nightly schedule sync

Once the sync works with [Running a command](#running-a-command), ask your
AWS team to add an **EventBridge Scheduler** schedule that runs the same
task every night at 2:15 AM with the command override
`["python","manage.py","sync_sis"]` (the console's **ECS RunTask** target
asks for the same cluster, task definition, network and override used
above).

**Connect the schedule live.** This platform has no folder for nightly
files, so the schedule should come straight from your SIS: read-only views
(`SIS_ADAPTER=sql`, with `SIS_DATABASE_URL` stored as a secret like
`DATABASE_URL`; for Banner, build the image with
`--build-arg DATABASE_DRIVERS=oracle`) or Banner 9 class search. Set them on
the app and on this job, as in [Changing a setting](#changing-a-setting). The
steps are in [Load your course schedule](set-up.md#3-load-your-course-schedule).
Uploading CSV files in the browser is the fallback, for a pilot or a one-off
fix.

The same job also reads the [instructor directory](../instructor-directory.md)
and the [department table](../departments.md), if you set them up. On this
platform, ask IT for them as an `https://` web address or a read-only database
view rather than a file, since the app has no folder IT can drop files into.

## 11. Backups

RDS backs up the database every day and keeps seven days (step 3). To
restore, open the database in the RDS console, choose **Actions**, then
**Restore to point in time**. Keep a copy of the passwords from step 2 in
your institution's password vault.

## 11a. Security settings for this setup

Most of the hardening is already in place:

- **Encrypted data.** The database and its backups are encrypted at rest
  (`--storage-encrypted` in step 3).
- **The app runs as an ordinary user** inside its container, not as an
  administrator.
- **Logs.** Everything Syllabrary writes, including its audit trail
  (sign-ins, publishing, admin changes), goes to the service's logs in
  **CloudWatch**. In the ECS console open **Clusters, default, Services,
  syllabrary**, then **Logs**. Your security office can forward those logs
  to their log system. For one JSON object per line, add the setting
  `LOG_FORMAT` = `json` ([Changing a setting](#changing-a-setting)).
- **Secrets** live in Secrets Manager (step 4), not in the image.

Two steps to do yourself once everything works over HTTPS:

1. **HSTS**, so browsers refuse plain HTTP to this address. Add the setting
   `DJANGO_HSTS_SECONDS` = `3600` ([Changing a setting](#changing-a-setting)).
   After a week with no problems, raise it to `31536000` (a year).
2. **Audit retention** (only if your institution sets one). Syllabrary keeps
   its in-app audit trail forever unless you say otherwise. To keep, for
   example, seven years, add the setting `AUDIT_RETENTION_DAYS` = `2557`, and
   ask your AWS team for a second EventBridge Scheduler schedule like the
   nightly sync (step 10) at 1:50 AM, with the command override
   `["python","manage.py","prune_audit_log","--days","2557"]`.

To check that nobody altered the audit trail directly in the database, run
`python manage.py verify_audit_log` with
[Running a command](#running-a-command). **You should see** `OK: ... chain
intact.` in the task's logs.

## 11b. Email and health alerts

Syllabrary can email your administrators when a sync fails, the HTTPS
certificate is about to expire, a database update is waiting, or the audit
trail was changed ([Site check, email and health alerts](../site-health.md)).

Ask IT for a mail relay that accepts **port 587 with a login** (cloud
platforms block port 25): your mail relay, Microsoft 365 or Google
Workspace SMTP relay, Amazon SES or similar, plus an approved sender
address. The request to copy is in [Set up email](../site-health.md#set-up-email).
Your database's own backups cover the data, so health checks shouldn't
expect Syllabrary backups: that's `BACKUP_MAX_AGE_HOURS=0` below.

1. Add these settings to the service ([Changing a setting](#changing-a-setting)),
   with your values: `EMAIL_HOST` (for example
   `email-smtp.us-east-1.amazonaws.com` for Amazon SES), `EMAIL_PORT` =
   `587`, `EMAIL_USE_TLS` = `true`, `EMAIL_HOST_USER`, `DEFAULT_FROM_EMAIL`,
   `ALERT_EMAILS`, `SYLLABRARY_SITE_URL` (your site's address) and
   `BACKUP_MAX_AGE_HOURS` = `0`. Put the relay password in Secrets Manager
   as `syllabrary/email-password` and add it as the secret
   `EMAIL_HOST_PASSWORD`.
2. Send yourself a test email ([Running a command](#running-a-command)):

   ```bash
   manage send_test_email you@example.edu
   ```

   **You should see** `Sent to you@example.edu` in the task's log.
3. Ask your AWS team for a third EventBridge Scheduler schedule like the
   nightly sync (step 10), running **every hour** (`cron(5 * * * ? *)`)
   with the command override `["python","manage.py","check_health"]`.

Then open **Site check** in Syllabrary's top menu and fix anything red.

## 12. Updating

In CloudShell, from the `syllabrary` folder (after the step 2 lines):

```bash
git pull
IMAGE=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com/syllabrary:latest
aws ecr get-login-password | docker login --username AWS --password-stdin ${IMAGE%%/*}
docker build -t $IMAGE . && docker push $IMAGE
aws ecs update-service --cluster default --service syllabrary --force-new-deployment >/dev/null
```

ECS starts the new version; database changes apply when it starts.
`git pull` follows the newest code; to stay on released versions, use
`git fetch --tags` and `git checkout vX.Y.Z` instead.

**Or use the published image (no build).** Each release has a signed,
scanned image that the project tests before publishing it, rebuilt every
week with the newest operating system fixes ([Releases](../releases.md)).
ECS can run it straight from GitHub's registry: in step 7 (or in a new task
definition revision) use `ghcr.io/mrothlis/syllabrary:0.9.1` (the release
you want) as the image instead of your ECR image, then
`aws ecs update-service --cluster default --service syllabrary --force-new-deployment`
each month (or after a security advisory) to pick up that week's rebuild.

**Going back.** Point the service at the previous image (or task definition
revision) and force a new deployment. If the new version changed the
database, also restore the database to just before the update with RDS
point-in-time restore. Try each update on a test copy first
([Running Syllabrary](../operations.md)).

## If CloudShell closed

Run the step 2 lines again **except** the two `PASSWORD` lines (the
passwords are already stored), then:

```bash
cd ~/syllabrary
```

## Troubleshooting

| Problem | What to do |
|---|---|
| See Syllabrary's log | ECS console: **Clusters, default, Services, syllabrary, Logs**. Or CloudWatch, log groups starting `/aws/ecs/default/syllabrary`. |
| The service keeps restarting, or the log says `could not connect` or `timeout` | The database rule in step 7 is missing. Run that block again. |
| "Bad Request (400)" | `DJANGO_ALLOWED_HOSTS` doesn't include the address you used (step 7 or 8). |
| `Unable to assume the service linked role` | IAM changes take a minute to spread. Wait a minute and run step 7 again. |
| `docker: command not found` in CloudShell | Your region's CloudShell may not include Docker. Build on any computer with Docker using the same commands, or ask IT. |

## Removing it

Delete the service in the ECS console (**Clusters, default, Services,
syllabrary, Delete**), which also removes its load balancer, then:

```bash
aws rds delete-db-instance --db-instance-identifier syllabrary-db --skip-final-snapshot >/dev/null
aws ecr delete-repository --repository-name syllabrary --force >/dev/null
for n in database-url secret-key admin-password email-password; do
  aws secretsmanager delete-secret --secret-id syllabrary/$n --force-delete-without-recovery >/dev/null
done
```
