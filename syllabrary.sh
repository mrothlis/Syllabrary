#!/usr/bin/env bash
# Syllabrary helper: one command for every everyday task on a server.
#
#   sudo ./syllabrary.sh help
#
# Full instructions: docs/install/linux-docker.md
set -euo pipefail

cd "$(dirname "$0")"
HERE="$(pwd)"
ENV_FILE="$HERE/.env"
BACKUP_DIR="${BACKUP_DIR:-$HERE/backups}"
BACKUP_KEEP="${BACKUP_KEEP:-}"
# Optional: a file holding a passphrase. When set, every backup is encrypted
# (AES-256) and only that passphrase can restore it. Keep a copy of the
# passphrase somewhere safe OFF this server, or the backups are useless.
BACKUP_PASSPHRASE_FILE="${BACKUP_PASSPHRASE_FILE:-}"
# Optional: where each backup is also copied as it is made, so losing this
# server doesn't lose the backups. A mounted folder (another disk, an SMB/NFS
# share) or an rclone remote such as "offsite:syllabrary-backups".
BACKUP_OFFSITE_DEST="${BACKUP_OFFSITE_DEST:-}"
CRON_FILE="/etc/cron.d/syllabrary"
LOG_FILE="/var/log/syllabrary.log"

say()  { printf '%s\n' "$*"; }
ok()   { printf '  OK       %s\n' "$*"; }
bad()  { printf '  PROBLEM  %s\n' "$*"; PROBLEMS=$((PROBLEMS + 1)); }
note() { printf '  NOTE     %s\n' "$*"; }
die()  { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
PROBLEMS=0

usage() {
  cat <<'EOF'
Usage: sudo ./syllabrary.sh COMMAND

Setting up
  setup            Guided setup, start to finish: installs Docker, asks a few questions,
                   starts Syllabrary, creates your administrator login, sets up email
                   alerts, and schedules backups and automatic updates. Start here.
  install-docker   Install Docker Engine and Docker Compose (Ubuntu or Debian)
  configure        Answer a few questions and write the settings file (.env)
  start            Build and start Syllabrary (also applies database updates)
  create-admin     Create an administrator login
  check            Check that everything is working, and say how to fix what isn't

Everyday
  status           Show whether each part is running
  logs [PART]      Show recent log lines (PART: app, db or caddy)
  stop             Stop Syllabrary (your data is kept)
  restart          Stop, then start
  sync [--term CODE ...]  Load the course schedule from your SIS now
  manage ARGS      Run any "python manage.py" command, e.g. manage import_syllabi --help
  demo             Load fictional sample data and logins (test installs only)

Keeping it safe
  backup           Save the database and settings to backups/ (and copy the backup
                   offsite, when BACKUP_OFFSITE_DEST in .env says where)
  verify-backup [FILE]
                   Restore the newest backup (or FILE) into a scratch database and
                   check it, proving the backups work. The real database is not
                   touched. schedule-jobs runs this monthly
  restore FILE [--with-files]
                   Put back a backup made by "backup" (replaces the database). With
                   --with-files, also put back the data folder, and save the backup's
                   settings as .env.from-backup for you to compare with .env
  schedule-jobs [--updates MODE]
                   Run a backup every night, a health check every hour, updates every
                   Sunday (MODE: all, fixes, security or off; see "update --auto"),
                   a restore test monthly, and a schedule sync if you want one
  update [--to vX.Y.Z | --patches-only | --auto]
                   Back up, switch to the newest released version (or the one named),
                   restart and run the smoke test. If the new version doesn't pass,
                   the old version and the backup are put back automatically.
                   On a release that is already current, downloads that release's
                   newest patched image (operating system fixes), if there is one.
                   --patches-only does only that, never moving to a new version.
                   --auto (what the Sunday job runs) does what AUTO_UPDATES in .env says:
                     all       security patches, fix releases, and feature releases that
                               have been out AUTO_UPDATE_WAIT_DAYS (7) and need no steps
                               by hand. Never a new major version.
                     fixes     security patches and fix releases (1.2.0 to 1.2.1) only
                     security  security patches of the installed version only
                     off       nothing
                   and emails administrators what it did
  rollback         Undo the last update: put back the version and database from before it
  smoke-test       Check that the running site works (pages, database, security headers)
  sso              Set up single sign-on (Microsoft Entra ID or another OpenID
                   Connect provider): answers a few questions, writes the settings
                   and prints exactly what to register with your identity team
  support-bundle   Collect logs, versions and health results (settings redacted)
                   into one file to attach when asking for help

Removing
  uninstall        Delete Syllabrary's containers and database from this server
EOF
}

# --- helpers ---------------------------------------------------------------

need_docker() {
  command -v docker >/dev/null 2>&1 || die "Docker is not installed. Run: sudo ./syllabrary.sh install-docker"
  if ! docker info >/dev/null 2>&1; then
    if [ "$(id -u)" -ne 0 ]; then
      die "This command needs administrator rights. Type sudo in front: sudo ./syllabrary.sh $CMD"
    fi
    die "Docker is installed but not running. Run: sudo systemctl start docker"
  fi
  docker compose version >/dev/null 2>&1 || die "Docker Compose is missing. Run: sudo ./syllabrary.sh install-docker"
}

need_env() {
  [ -f "$ENV_FILE" ] || die "There is no settings file yet. Run: sudo ./syllabrary.sh configure"
}

env_get() {  # env_get NAME -> value from .env, or empty
  [ -f "$ENV_FILE" ] || return 0
  sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1
}

env_set() {  # env_set NAME VALUE: change that line in .env, or add it at the end
  local tmp
  tmp="$(mktemp)"
  { grep -v "^$1=" "$ENV_FILE" || true; printf '%s=%s\n' "$1" "$2"; } > "$tmp"
  cat "$tmp" > "$ENV_FILE"; rm -f "$tmp"
  chmod 600 "$ENV_FILE"
}

yes_no() {  # yes_no PROMPT DEFAULT(yes|no) -> returns 0 for yes
  ask "$1 (yes/no)" "$2"
  case "$REPLY" in y|Y|yes|YES|Yes) return 0 ;; *) return 1 ;; esac
}

server_tz() {  # the server's own time zone name, or UTC
  local z
  z="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
  [ -n "$z" ] || z="$(readlink /etc/localtime 2>/dev/null | sed -n 's|.*/zoneinfo/||p' || true)"
  printf '%s' "${z:-UTC}"
}

dc() { docker compose "$@"; }

# --- Which image runs -------------------------------------------------------
# Each release has a published, signed and scanned image (docs/releases.md), rebuilt
# every week with the newest operating system security fixes. When .env names it in
# SYLLABRARY_IMAGE and this folder is on a release, that image is downloaded and run,
# so this server needs no build tools. Otherwise the image is built here from this folder.
PUBLISHED_IMAGE="ghcr.io/mrothlis/syllabrary"

release_tag() {  # 1.2.3 when this folder is exactly on release v1.2.3, else nothing
  git -C "$HERE" describe --tags --exact-match HEAD 2>/dev/null | sed -n 's/^v//p' || true
}

set_image() {  # sets SYLLABRARY_IMAGE and SYLLABRARY_TAG for docker compose; USING_PUBLISHED=yes|no
  local repo tag
  repo="$(env_get SYLLABRARY_IMAGE)"; tag="$(release_tag)"
  # The published image has the PostgreSQL driver only; other database drivers are built here.
  [ -z "$(env_get DATABASE_DRIVERS)" ] || repo=""
  if [ -n "$repo" ] && [ -n "$tag" ]; then
    export SYLLABRARY_IMAGE="$repo" SYLLABRARY_TAG="$tag"; USING_PUBLISHED=yes
  else
    export SYLLABRARY_IMAGE="syllabrary" SYLLABRARY_TAG="local"; USING_PUBLISHED=no
  fi
}

image_id() { docker image inspect -f '{{.Id}}' "$SYLLABRARY_IMAGE:$SYLLABRARY_TAG" 2>/dev/null || true; }

# Download the release's image; fall back to building here if it can't be downloaded.
pull_image() {
  [ "$USING_PUBLISHED" = yes ] || return 0
  if dc pull --quiet app >/dev/null 2>&1; then return 0; fi
  if [ -n "$(image_id)" ]; then
    note "Couldn't check $SYLLABRARY_IMAGE:$SYLLABRARY_TAG for a newer copy; using the one already on this server."
    return 0
  fi
  note "Couldn't download $SYLLABRARY_IMAGE:$SYLLABRARY_TAG, so building the image on this server instead."
  export SYLLABRARY_IMAGE="syllabrary" SYLLABRARY_TAG="local"; USING_PUBLISHED=no
}

app_running() { [ -n "$(dc ps --status running -q app 2>/dev/null)" ]; }

random_string() {  # random_string LENGTH  (letters and digits only)
  local s=""
  while [ "${#s}" -lt "$1" ]; do
    s="$s$(head -c 512 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9')"
  done
  printf '%s' "${s:0:$1}"
}

first_host() {
  local hosts; hosts="$(env_get DJANGO_ALLOWED_HOSTS)"
  printf '%s' "${hosts%%,*}"
}

# Ask a question; $3 is the default. Answer goes in REPLY.
ask() {
  local prompt="$1" default="${2:-}"
  if [ -n "$default" ]; then
    printf '%s [%s]: ' "$prompt" "$default"
  else
    printf '%s: ' "$prompt"
  fi
  read -r REPLY || REPLY=""
  [ -n "$REPLY" ] || REPLY="$default"
}

wait_for_app() {  # wait until the app answers, up to ~3 minutes
  local code
  for _ in $(seq 1 90); do
    code="$(dc exec -T app python -c "import urllib.request,sys
try:
    r = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/', headers={'Host': 'localhost', 'X-Forwarded-Proto': 'https'}), timeout=5)
    print(r.status)
except urllib.error.HTTPError as e:
    print(e.code)
except Exception:
    print(0)" 2>/dev/null || true)"
    if [ "$code" = "200" ]; then return 0; fi
    sleep 2
  done
  return 1
}

# --- commands --------------------------------------------------------------

# Everything a new server needs, in order, asking only what it must. Safe to run
# again: each step keeps what is already there.
cmd_setup() {
  [ "$(id -u)" -eq 0 ] || die "Type sudo in front: sudo ./syllabrary.sh setup"
  [ -t 0 ] || die "setup asks questions, so run it yourself in a terminal (not from a script). For a scripted install, see docs/install/linux-docker.md."
  IN_SETUP=yes
  say "Syllabrary guided setup"
  say "======================="
  say "About 15 minutes, most of it waiting for downloads. Press Enter to accept the"
  say "suggestion in [brackets]. You can stop at any point and run this again later:"
  say "each step keeps what is already done."
  say ""

  say "--- Step 1 of 6: Docker ---"
  cmd_install_docker
  say ""

  say "--- Step 2 of 6: Web address, HTTPS, time zone ---"
  if [ -f "$ENV_FILE" ] && ! yes_no "A settings file already exists. Go through these questions again?" "no"; then
    say "Keeping the settings you have."
  else
    cmd_configure "$@"
  fi
  say ""

  say "--- Step 3 of 6: Start Syllabrary ---"
  cmd_start
  say ""

  say "--- Step 4 of 6: Your administrator login ---"
  local admins
  admins="$(dc exec -T app python manage.py shell -c "from django.contrib.auth import get_user_model
print(get_user_model().objects.filter(is_superuser=True).count())" 2>/dev/null | tail -n 1 || true)"
  if [ "${admins:-0}" != "0" ]; then
    say "An administrator login already exists. Add more later with: sudo ./syllabrary.sh create-admin"
  else
    say "Give an email address: health alerts and update reports go to administrators by email."
    cmd_create_admin
  fi
  say ""

  say "--- Step 5 of 6: Email for alerts and update reports (optional) ---"
  setup_email
  say ""

  say "--- Step 6 of 6: Nightly backups, health checks and automatic updates ---"
  cmd_schedule_jobs
  say ""

  say "--- Checking everything ---"
  cmd_check || true
  say ""
  local host; host="$(env_get SITE_ADDRESS)"
  say "Setup is finished. What's next:"
  if [ -z "$host" ] || [ "$host" = "localhost" ]; then
    say "  1. Open http://localhost:8000/admin/ on this server and sign in."
  else
    say "  1. Open https://$host/admin/ and sign in with the login you just made."
  fi
  say "  2. Follow the Get started page. It lists what is left (the schedule, single"
  say "     sign-on, the LMS) and who usually does each part."
  say "     For single sign-on, \"sudo ./syllabrary.sh sso\" walks you through it."
  if [ -n "$(env_get BACKUP_PASSPHRASE_FILE)" ]; then
    say "  3. Copy the backup passphrase to a safe place now:  sudo cat $(env_get BACKUP_PASSPHRASE_FILE)"
  fi
}

# Ask for the mail relay, save it, and send a test email.
setup_email() {
  if [ -n "$(env_get EMAIL_HOST)" ]; then
    say "Email is already set up through $(env_get EMAIL_HOST)."
    return 0
  fi
  say "Syllabrary emails administrators when something needs attention (a failed backup"
  say "or sync, an expiring certificate) and after each automatic update. It needs a mail"
  say "relay your email team allows it to send through. You can also do this later on the"
  say "Connections page in the admin."
  yes_no "Set up email now?" "yes" || { note "Skipped. Without email, nobody is told about problems."; return 0; }
  ask "   Mail relay address (for example smtp-relay.example.edu)" ""
  [ -n "$REPLY" ] || { note "Skipped: no relay address given."; return 0; }
  local relay="$REPLY" port tls sender to
  ask "   Port (25 for most campus relays, 587 for one that needs a login)" "25"; port="$REPLY"
  ask "   Send from (an address the relay accepts, such as syllabus-noreply@example.edu)" ""; sender="$REPLY"
  ask "   Send alerts to (leave blank for every administrator)" ""; to="$REPLY"
  tls=false; [ "$port" = "587" ] && tls=true
  env_set EMAIL_HOST "$relay"
  env_set EMAIL_PORT "$port"
  env_set EMAIL_USE_TLS "$tls"
  [ -z "$sender" ] || env_set DEFAULT_FROM_EMAIL "$sender"
  [ -z "$to" ] || env_set ALERT_EMAILS "$to"
  if [ "$port" = "587" ]; then
    ask "   Relay login (blank if none)" ""
    if [ -n "$REPLY" ]; then
      env_set EMAIL_HOST_USER "$REPLY"
      printf '   Relay password (it does not show while you type): '
      local pw; read -rs pw || pw=""; printf '\n'
      env_set EMAIL_HOST_PASSWORD "$pw"
    fi
  fi
  say "Saved. Restarting Syllabrary so it uses the new settings..."
  dc up -d --no-build app >/dev/null 2>&1 || true
  wait_for_health || true
  if dc exec -T app python manage.py send_test_email; then
    ok "Test email sent."
  else
    note "The test email didn't go out. Fix the EMAIL_ lines in .env (or the Connections page), then run:"
    note "  sudo ./syllabrary.sh manage send_test_email"
  fi
}

cmd_install_docker() {
  [ "$(id -u)" -eq 0 ] || die "Type sudo in front: sudo ./syllabrary.sh install-docker"
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    say "Docker and Docker Compose are already installed:"
    docker --version; docker compose version
    systemctl enable --now docker >/dev/null 2>&1 || true
    return 0
  fi
  [ -f /etc/os-release ] || die "Can't tell which Linux this is. Install Docker by hand: https://docs.docker.com/engine/install/"
  # shellcheck disable=SC1091
  . /etc/os-release
  case "${ID:-}" in
    ubuntu|debian) ;;
    *) die "This helper knows Ubuntu and Debian. For ${PRETTY_NAME:-this system}, follow https://docs.docker.com/engine/install/" ;;
  esac
  say "Installing Docker from Docker's official package repository (about 2 minutes)..."
  apt-get update
  apt-get install -y ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' \
    "$(dpkg --print-architecture)" "$ID" "${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker >/dev/null 2>&1 || true
  say ""
  docker --version
  docker compose version
  say ""
  [ -n "${IN_SETUP:-}" ] || say "Docker is installed. Next: sudo ./syllabrary.sh configure"
}

cmd_configure() {
  local host="" https="" tz="" environment="" assume_yes=no
  while [ $# -gt 0 ]; do
    case "$1" in
      --host) host="$2"; shift 2 ;;
      --https) https="$2"; shift 2 ;;
      --timezone) tz="$2"; shift 2 ;;
      --environment) environment="$2"; shift 2 ;;
      --yes|-y) assume_yes=yes; shift ;;
      *) die "Unknown option for configure: $1" ;;
    esac
  done

  local secret dbpass new_install=no backup_lines=""
  secret="$(env_get DJANGO_SECRET_KEY)"
  dbpass="$(env_get POSTGRES_PASSWORD)"
  [ -f "$ENV_FILE" ] || new_install=yes
  if [ -f "$ENV_FILE" ]; then
    local copy; copy="$ENV_FILE.backup-$(date +%Y%m%d-%H%M%S)"
    cp "$ENV_FILE" "$copy"
    say "You already have a settings file. A copy is saved as $(basename "$copy")."
    say "Your secret key and database password are kept as they are."
    say ""
  fi
  case "$secret" in ""|change-me*) secret="$(random_string 64)" ;; esac
  # The database keeps the password it was first created with, so only make a
  # new one if no database exists yet.
  if [ -z "$dbpass" ] || [ "$dbpass" = "syllabrary" ]; then
    if docker volume ls -q 2>/dev/null | grep -qx "$(basename "$HERE" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')_pgdata"; then
      dbpass="${dbpass:-syllabrary}"
      note "A database already exists, so its password is left as it was."
    else
      dbpass="$(random_string 32)"
    fi
  fi

  # Suggest the current answers when the settings file already exists.
  if [ -z "$host" ]; then
    host="$(env_get SITE_ADDRESS)"
    [ "$host" != "localhost" ] || host=""
  fi
  if [ -z "$https" ] && [ -n "$host" ] && [ -f "$ENV_FILE" ]; then
    if [ -n "$(env_get COMPOSE_PROFILES)" ]; then https="$(env_get HTTPS_MODE)"; else https="none"; fi
  fi

  if [ "$assume_yes" = no ]; then
    say "Syllabrary setup. Press Enter to accept the suggestion in [brackets]."
    say ""
    say "1. Web address"
    say "   The name people will type to reach Syllabrary, without https://"
    say "   For example: syllabus.example.edu"
    say "   Leave it blank (or type localhost) for a test that only works on this computer."
    ask "   Web address" "$host"; host="$REPLY"
    say ""
  fi
  host="${host#https://}"; host="${host#http://}"; host="${host%%/*}"
  host="$(printf '%s' "$host" | tr '[:upper:]' '[:lower:]')"
  [ -n "$host" ] || host="localhost"

  if [ -z "$https" ]; then
    if [ "$host" = "localhost" ]; then https="none"; else https="automatic"; fi
  fi
  if [ "$assume_yes" = no ] && [ "$host" != "localhost" ]; then
    say "2. How should HTTPS (the padlock) work?"
    say "   automatic        Free certificate from Let's Encrypt. The web address must be"
    say "                    in public DNS, pointing at this server, with ports 80 and 443 open"
    say "                    to the internet."
    say "   own-certificate  Your institution gives you certificate files (see docs/install/linux-docker.md)."
    say "   test-certificate A certificate made on this server. Browsers show a warning."
    say "                    Fine for a test; not for real use."
    say "   none             Another web server or load balancer in front already does HTTPS."
    ask "   HTTPS" "$https"; https="$REPLY"
    say ""
  fi
  case "$https" in
    automatic|own-certificate|test-certificate|none) ;;
    *) die "HTTPS must be one of: automatic, own-certificate, test-certificate, none" ;;
  esac

  [ -n "$tz" ] || tz="$(env_get TIME_ZONE)"
  [ -n "$tz" ] || tz="$(server_tz)"
  if [ "$assume_yes" = no ]; then
    say "3. Your institution's time zone, as a name such as America/Chicago, Europe/London,"
    say "   Africa/Nairobi, Asia/Singapore or Australia/Sydney."
    ask "   Time zone" "$tz"; tz="$REPLY"
    say ""
  fi
  if [ -d /usr/share/zoneinfo ] && [ ! -f "/usr/share/zoneinfo/$tz" ]; then
    die "\"$tz\" isn't a time zone name. Examples: America/Chicago, Europe/London, Asia/Singapore."
  fi

  [ -n "$environment" ] || environment="$(env_get SYLLABRARY_ENVIRONMENT)"
  [ -n "$environment" ] || environment="production"
  if [ "$assume_yes" = no ]; then
    say "4. Which copy of Syllabrary is this?"
    say "   production   the real site faculty and students use"
    say "   test         a copy for trying updates and settings first (shows a TEST banner)"
    say "   development  a copy for changing the code (shows a DEVELOPMENT banner)"
    ask "   Which copy" "$environment"; environment="$REPLY"
    say ""
  fi
  case "$environment" in
    production|test|development) ;;
    *) die "The copy must be one of: production, test, development" ;;
  esac

  local hosts origins profiles="" app_port="127.0.0.1:8000" proxy=true redirect=true
  if [ "$host" = "localhost" ]; then
    hosts="localhost,127.0.0.1"; origins="http://localhost:8000,http://127.0.0.1:8000"
    proxy=false; redirect=false; https="none"
  else
    hosts="$host,localhost,127.0.0.1"; origins="https://$host"
    [ "$https" = "none" ] || profiles="https"
    if [ "$https" = "none" ]; then
      redirect=false
      local other="no"
      case "$(env_get APP_PORT)" in 0.0.0.0:*) other="yes"; app_port="0.0.0.0:8000" ;; esac
      if [ "$assume_yes" = no ]; then
        say "5. Is the web server that does HTTPS on another computer? (yes/no)"
        ask "   Another computer" "$other"
        case "$REPLY" in y|Y|yes|YES|Yes) app_port="0.0.0.0:8000" ;; *) app_port="127.0.0.1:8000" ;; esac
        say ""
      fi
    fi
  fi
  local https_mode="$https"; [ "$https_mode" != "none" ] || https_mode="automatic"

  # Keep anything else the file already had (SIS settings and so on).
  local keep=""
  if [ -f "$ENV_FILE" ]; then
    keep="$(grep -Ev '^(#|$|DJANGO_SECRET_KEY=|DJANGO_DEBUG=|DJANGO_ALLOWED_HOSTS=|DJANGO_CSRF_TRUSTED_ORIGINS=|DJANGO_BEHIND_HTTPS_PROXY=|DJANGO_SSL_REDIRECT=|DATABASE_URL=|POSTGRES_PASSWORD=|TIME_ZONE=|SYLLABRARY_ENVIRONMENT=|SYLLABRARY_IMAGE=|COMPOSE_PROFILES=|SITE_ADDRESS=|HTTPS_MODE=|APP_PORT=)' "$ENV_FILE" || true)"
  fi
  # Use the published, signed image of each release (docs/releases.md) unless this
  # server was set to build its own (SYLLABRARY_IMAGE= with nothing after it).
  local image="$PUBLISHED_IMAGE"
  if [ -f "$ENV_FILE" ] && grep -q '^SYLLABRARY_IMAGE=' "$ENV_FILE"; then
    image="$(env_get SYLLABRARY_IMAGE)"
  fi
  [ -n "$keep" ] || keep="SIS_ADAPTER=csv
SIS_CSV_DIR=/data/schedule"

  # New installs encrypt their backups: backups hold this settings file (with
  # its secret key and database password), the LTI private key and faculty CVs.
  # Existing installs keep what they had; see docs/security.md, Backups.
  local passfile="$HERE/backup-passphrase"
  if [ "$new_install" = yes ] && ! printf '%s\n' "$keep" | grep -q '^BACKUP_PASSPHRASE_FILE='; then
    [ -f "$passfile" ] || (umask 077; random_string 48 > "$passfile")
    chmod 600 "$passfile"
    backup_lines="# --- Backups: encrypted with the passphrase in this file. Keep a copy of it somewhere safe. ---
BACKUP_PASSPHRASE_FILE=$passfile"
  fi

  umask 077
  cat > "$ENV_FILE" <<EOF
# Syllabrary settings, written by "syllabrary.sh configure" on $(date +%Y-%m-%d).
# Every setting is explained in docs/install/linux-docker.md (Appendix B).
# Keep this file private: it holds passwords. After changing it, run:
#   sudo ./syllabrary.sh restart

# --- Web address and HTTPS ---
SITE_ADDRESS=$host
DJANGO_ALLOWED_HOSTS=$hosts
DJANGO_CSRF_TRUSTED_ORIGINS=$origins
DJANGO_BEHIND_HTTPS_PROXY=$proxy
DJANGO_SSL_REDIRECT=$redirect
COMPOSE_PROFILES=$profiles
HTTPS_MODE=$https_mode
APP_PORT=$app_port

# --- Security (generated; never share these) ---
DJANGO_SECRET_KEY=$secret
DJANGO_DEBUG=false
POSTGRES_PASSWORD=$dbpass
DATABASE_URL=postgres://syllabrary:$dbpass@db:5432/syllabrary

# --- Institution ---
TIME_ZONE=$tz
# production, test or development (test and development show a banner on every page)
SYLLABRARY_ENVIRONMENT=$environment

# --- Which image to run: each release's published, signed image (docs/releases.md).
# Leave it empty (SYLLABRARY_IMAGE=) to build the image on this server instead.
SYLLABRARY_IMAGE=$image

# --- Course schedule and other settings ---
$keep

$backup_lines
EOF
  umask 022
  chmod 600 "$ENV_FILE"

  mkdir -p data/schedule data/import data/theme data/certs
  chown -R 1000:1000 data/schedule data/import data/theme 2>/dev/null || true

  say "Settings saved in .env"
  say ""
  say "  Web address:  $host"
  say "  HTTPS:        $https"
  say "  Time zone:    $tz"
  say "  This copy:    $environment"
  say ""
  if [ "$https" = "own-certificate" ]; then
    say "Before starting, copy your certificate files to:"
    say "  $HERE/data/certs/certificate.pem"
    say "  $HERE/data/certs/private-key.pem"
    say ""
  fi
  if [ -n "$backup_lines" ]; then
    say "Backups will be encrypted. The passphrase is in:"
    say "  $passfile"
    say "IMPORTANT: copy that passphrase to a safe place now (your password manager or"
    say "your IT department's secrets vault). Without it, nobody can restore a backup,"
    say "for example after this server is lost. Show it with:  sudo cat $passfile"
    say ""
  elif [ -z "$(env_get BACKUP_PASSPHRASE_FILE)" ]; then
    note "Backups are not encrypted. To encrypt them, see docs/security.md (Backups)."
    say ""
  fi
  [ -n "${IN_SETUP:-}" ] || say "Next: sudo ./syllabrary.sh start"
}

cmd_start() {
  need_docker; need_env
  if [ "$(env_get HTTPS_MODE)" = "own-certificate" ] && [ -n "$(env_get COMPOSE_PROFILES)" ]; then
    [ -f data/certs/certificate.pem ] && [ -f data/certs/private-key.pem ] || \
      die "HTTPS is set to own-certificate, but data/certs/certificate.pem and data/certs/private-key.pem are not both there yet."
  fi
  if ! { start_app && verify_app; }; then
    say ""
    say "Syllabrary isn't working yet. The last log lines:"
    dc logs --tail 40 app || true
    die "See the Troubleshooting part of docs/install/linux-docker.md, or run: sudo ./syllabrary.sh check"
  fi
  say ""
  local host; host="$(env_get SITE_ADDRESS)"
  if [ -z "$host" ] || [ "$host" = "localhost" ]; then
    say "Syllabrary is running at http://localhost:8000"
  elif [ -n "$(env_get COMPOSE_PROFILES)" ]; then
    say "Syllabrary is running at https://$host"
  else
    say "Syllabrary is running on port 8000 of this server, for your HTTPS web server to pass to."
  fi
}

# Start (or restart) everything with the image for this folder's version, and wait
# until the site answers. Returns non-zero instead of stopping the script.
start_app() {
  set_image
  pull_image
  if [ "$USING_PUBLISHED" = yes ]; then
    say "Starting Syllabrary $SYLLABRARY_TAG (published image $SYLLABRARY_IMAGE)..."
    dc up -d --no-build --remove-orphans || return 1
  else
    say "Building and starting Syllabrary. The first time takes a few minutes..."
    dc up -d --build --remove-orphans || return 1
  fi
  say "Waiting for Syllabrary to answer..."
  wait_for_health
}

# The site answers AND passes the smoke test (pages, database updates, security headers).
verify_app() {
  wait_for_health || { say "Syllabrary doesn't answer (its web server or database isn't up)."; return 1; }
  if ! dc exec -T app python manage.py help smoke_test >/dev/null 2>&1; then
    wait_for_app; return  # an older version without the smoke test: its home page must answer
  fi
  local try
  for try in 1 2 3; do
    dc exec -T app python manage.py smoke_test && return 0
    [ "$try" = 3 ] || { say "Trying again in 10 seconds..."; sleep 10; }
  done
  return 1
}

wait_for_health() {  # until /healthz answers (web server and database up), up to ~3 minutes
  for _ in $(seq 1 90); do
    dc exec -T app python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=5)" \
      >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

cmd_smoke_test() {
  need_docker; need_env
  app_running || die "Syllabrary isn't running. Start it first: sudo ./syllabrary.sh start"
  dc exec -T app python manage.py smoke_test "$@"
}

cmd_stop()    { need_docker; dc down; say "Stopped. Your data is kept. Start again with: sudo ./syllabrary.sh start"; }
cmd_restart() { need_docker; need_env; dc down; cmd_start; }
cmd_status()  { need_docker; dc ps -a; }
cmd_logs()    { need_docker; dc logs --tail 200 "$@"; }

cmd_manage() {
  need_docker; need_env
  app_running || die "Syllabrary isn't running. Start it first: sudo ./syllabrary.sh start"
  if [ -t 0 ]; then dc exec app python manage.py "$@"; else dc exec -T app python manage.py "$@"; fi
}

cmd_create_admin() {
  say "Choose a username, an email (optional; press Enter to skip) and a strong password."
  say "The password doesn't show while you type. That's normal."
  cmd_manage createsuperuser
}

cmd_sync() { cmd_manage sync_sis "$@"; }

cmd_demo() {
  say "This loads FICTIONAL sample courses and creates sample logins."
  say "Use it only on a test install, never on the real one."
  if [ -t 0 ]; then ask "Type yes to continue" ""; [ "$REPLY" = "yes" ] || die "Nothing was changed."; fi
  cmd_manage setup_demo --csv-dir /app/sample_data
}

cmd_backup() {
  need_docker; need_env
  [ -n "$(dc ps --status running -q db 2>/dev/null)" ] || die "The database isn't running. Start it first: sudo ./syllabrary.sh start"
  mkdir -p "$BACKUP_DIR"; chmod 700 "$BACKUP_DIR"
  local stamp work file
  stamp="$(date +%Y-%m-%d-%H%M%S)"
  work="$(mktemp -d)"
  file="$BACKUP_DIR/syllabrary-$stamp.tar.gz"
  dc exec -T db pg_dump -U syllabrary --clean --if-exists --no-owner syllabrary > "$work/database.sql" \
    || { rm -rf "$work"; die "The database backup failed."; }
  [ -s "$work/database.sql" ] || { rm -rf "$work"; die "The database backup came out empty."; }
  cp "$ENV_FILE" "$work/settings.env"
  [ -d data ] && tar -C "$HERE" --exclude='data/import' -cf "$work/data.tar" data 2>/dev/null || true
  version_info > "$work/VERSION.txt"
  {
    printf 'Syllabrary backup made %s on %s\n' "$(date)" "$(hostname)"
    cat "$work/VERSION.txt"
    printf 'Restore with: sudo ./syllabrary.sh restore %s\n' "$(basename "$file")"
    printf 'Add --with-files to also put back the data folder and see the saved settings.\n'
  } > "$work/README.txt"
  umask 077
  tar -C "$work" -czf "$file" .
  if [ -z "$BACKUP_PASSPHRASE_FILE" ]; then
    say ""
    say "*******************************************************************************"
    say "WARNING: this backup is NOT encrypted."
    say "It holds your settings file (secret key and database password), the LMS"
    say "signing key and faculty CVs. Anyone who gets a copy can read them."
    say "To encrypt backups from now on, see docs/security.md (Backups)."
    say "*******************************************************************************"
    say ""
  fi
  if [ -n "$BACKUP_PASSPHRASE_FILE" ]; then
    [ -r "$BACKUP_PASSPHRASE_FILE" ] || { rm -rf "$work" "$file"; die "Can't read BACKUP_PASSPHRASE_FILE ($BACKUP_PASSPHRASE_FILE)."; }
    openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -salt -pass "file:$BACKUP_PASSPHRASE_FILE" \
      -in "$file" -out "$file.enc" || { rm -rf "$work" "$file" "$file.enc"; die "Encrypting the backup failed."; }
    rm -f "$file"; file="$file.enc"
  fi
  umask 022
  rm -rf "$work"
  # Keep only the newest BACKUP_KEEP backups.
  ls -1t "$BACKUP_DIR"/syllabrary-*.tar.gz* 2>/dev/null | tail -n +"$((BACKUP_KEEP + 1))" | while read -r old; do rm -f "$old"; done
  say "Backup saved: $file ($(du -h "$file" | cut -f1))"
  LAST_BACKUP="$file"
  # Tell Syllabrary, for its Site check page and health alerts (never fails the backup).
  if app_running; then dc exec -T app python manage.py record_backup --note "$(basename "$file")" >/dev/null 2>&1 || true; fi
  if [ -n "$BACKUP_OFFSITE_DEST" ]; then
    offsite_copy "$file"
  else
    say "Copy backups to another place too (another server or storage), in case this server is lost."
    say "Set BACKUP_OFFSITE_DEST in .env and this command does it for you."
  fi
}

# offsite_copy FILE: copy a finished backup to BACKUP_OFFSITE_DEST. An existing
# folder (another disk, a mounted SMB/NFS share) is copied to directly;
# otherwise a value with a ":" is used as an rclone remote.
# A failed copy never fails the backup itself; it is recorded, and the Site
# check page and health alerts say so.
offsite_copy() {
  local file="$1" dest="$BACKUP_OFFSITE_DEST" problem=""
  if [ -d "$dest" ]; then
    if ! cp "$file" "$dest/" 2>/dev/null; then
      problem="Couldn't write the backup to $dest. Is it full, or read-only?"
    else
      # Keep the same number of backups offsite as locally.
      ls -1t "$dest"/syllabrary-*.tar.gz* 2>/dev/null | tail -n +"$((BACKUP_KEEP + 1))" | while read -r old; do rm -f "$old"; done
    fi
  else
    case "$dest" in
      *:*)
        if ! command -v rclone >/dev/null 2>&1; then
          problem="BACKUP_OFFSITE_DEST looks like an rclone remote ($dest), but rclone isn't installed (sudo apt install rclone)."
        elif ! rclone copyto "$file" "$dest/$(basename "$file")" >/dev/null 2>&1; then
          problem="rclone couldn't copy the backup to $dest. Check: rclone lsd ${dest%%:*}:"
        fi
        ;;
      *)
        problem="BACKUP_OFFSITE_DEST ($dest) isn't a folder. Is the share mounted?"
        ;;
    esac
  fi
  if [ -n "$problem" ]; then
    say "WARNING: the backup was saved on this server, but the offsite copy failed:"
    say "  $problem"
    if app_running; then dc exec -T app python manage.py record_backup --offsite --failed --note "$problem" >/dev/null 2>&1 || true; fi
    return 0
  fi
  say "Offsite copy saved: $dest/$(basename "$file")"
  if app_running; then dc exec -T app python manage.py record_backup --offsite --note "to $dest" >/dev/null 2>&1 || true; fi
}

# Restore the newest backup (or the named one) into a throwaway database and
# check what came out, proving the backups can actually be restored. The real
# database is never touched. schedule-jobs runs this monthly; the result shows
# on the Site check page, and health alerts email administrators when it fails.
cmd_verify_backup() {
  need_docker; need_env
  local file="${1:-}"
  if [ -z "$file" ]; then
    file="$(ls -1t "$BACKUP_DIR"/syllabrary-*.tar.gz* 2>/dev/null | head -n 1 || true)"
    [ -n "$file" ] || die "There are no backups in $BACKUP_DIR yet. Make one first: sudo ./syllabrary.sh backup"
  fi
  [ -f "$file" ] || [ ! -f "$BACKUP_DIR/$file" ] || file="$BACKUP_DIR/$file"
  [ -f "$file" ] || die "Can't find $file"
  say "Restore test: putting $(basename "$file") into a scratch database. The real database is not touched."
  local work image name=syllabrary-restore-test problem="" detail="" tables=0 migrations=0
  work="$(mktemp -d)"
  image="$(sed -n 's/^ *image: *\(postgres:[^ ]*\).*/\1/p' "$HERE/docker-compose.yml" | head -n 1)"
  [ -n "$image" ] || image="postgres:17"
  if ! unpack_backup "$file" "$work"; then
    problem="the backup file couldn't be read"
  else
    docker rm -f "$name" >/dev/null 2>&1 || true
    if ! docker run -d --name "$name" -e POSTGRES_USER=verify -e POSTGRES_PASSWORD=verify -e POSTGRES_DB=verify "$image" >/dev/null 2>&1; then
      problem="the scratch database ($image) couldn't start"
    else
      local ready=no
      for _ in $(seq 1 30); do
        if docker exec "$name" pg_isready -U verify >/dev/null 2>&1; then ready=yes; break; fi
        sleep 2
      done
      if [ "$ready" = no ]; then
        problem="the scratch database never became ready"
      elif ! docker exec -i "$name" psql -U verify -d verify -v ON_ERROR_STOP=1 -q < "$work/database.sql" >/dev/null 2>"$work/load-errors"; then
        problem="loading the backup into the scratch database failed: $(tail -n 1 "$work/load-errors" 2>/dev/null | cut -c1-200)"
      else
        tables="$(docker exec "$name" psql -U verify -d verify -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'" 2>/dev/null | tr -d '[:space:]')"
        migrations="$(docker exec "$name" psql -U verify -d verify -tAc "SELECT count(*) FROM django_migrations" 2>/dev/null | tr -d '[:space:]')"
        if [ "${tables:-0}" -lt 20 ] 2>/dev/null || [ "${migrations:-0}" -lt 1 ] 2>/dev/null; then
          problem="the restored database looks wrong (${tables:-0} tables, ${migrations:-0} database updates applied)"
        else
          detail="$(basename "$file"): $tables tables restored"
        fi
      fi
    fi
    docker rm -f "$name" >/dev/null 2>&1 || true
  fi
  rm -rf "$work"
  if [ -n "$problem" ]; then
    say "FAILED: $problem"
    say "Until this is fixed, assume the backups cannot be restored. See docs/site-health.md."
    if app_running; then dc exec -T app python manage.py record_backup --verified --failed --note "$problem" >/dev/null 2>&1 || true; fi
    return 1
  fi
  say "OK: the backup restores cleanly ($detail)."
  if app_running; then dc exec -T app python manage.py record_backup --verified --note "$detail" >/dev/null 2>&1 || true; fi
}

cmd_restore() {
  need_docker; need_env
  local file="" with_files=no arg
  for arg in "$@"; do
    case "$arg" in
      --with-files) with_files=yes ;;
      -*) die "Unknown option: $arg" ;;
      *) file="$arg" ;;
    esac
  done
  [ -n "$file" ] || { say "Backups on this server:"; ls -1t "$BACKUP_DIR"/syllabrary-*.tar.gz* 2>/dev/null || say "  (none)"; die "Say which one: sudo ./syllabrary.sh restore backups/syllabrary-DATE.tar.gz"; }
  [ -f "$file" ] || [ ! -f "$BACKUP_DIR/$file" ] || file="$BACKUP_DIR/$file"
  [ -f "$file" ] || die "Can't find $file"
  local work; work="$(mktemp -d)"
  unpack_backup "$file" "$work" || { rm -rf "$work"; exit 1; }
  compare_versions "$work/VERSION.txt"
  say "This REPLACES everything in Syllabrary's database with the backup:"
  say "  $file"
  [ "$with_files" = no ] || say "It also puts back the files in the data folder from the backup."
  if [ -t 0 ]; then ask "Type yes to continue" ""; [ "$REPLY" = "yes" ] || { rm -rf "$work"; die "Nothing was changed."; }; fi
  say "Making a safety backup of the current data first..."
  cmd_backup
  load_database "$work" \
    || { rm -rf "$work"; die "Restoring the database failed. Your safety backup is the newest file in $BACKUP_DIR."; }
  say "Database restored."
  if [ "$with_files" = yes ]; then restore_files "$work"; fi
  rm -rf "$work"
  say "Starting Syllabrary..."
  cmd_start
}

# unpack_backup FILE WORKDIR: decrypt (if needed) and unpack a backup made by "backup".
unpack_backup() {
  local file="$1" work="$2"
  if [ "${file%.enc}" != "$file" ]; then
    [ -r "${BACKUP_PASSPHRASE_FILE:-}" ] || { say "ERROR: This backup is encrypted. Set BACKUP_PASSPHRASE_FILE to the file with its passphrase." >&2; return 1; }
    openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -pass "file:$BACKUP_PASSPHRASE_FILE" \
      -in "$file" -out "$work/backup.tar.gz" || { say "ERROR: Couldn't decrypt the backup: wrong passphrase?" >&2; return 1; }
    tar -C "$work" -xzf "$work/backup.tar.gz" || { say "ERROR: That file isn't a Syllabrary backup." >&2; return 1; }
  else
    tar -C "$work" -xzf "$file" || { say "ERROR: That file isn't a Syllabrary backup." >&2; return 1; }
  fi
  [ -s "$work/database.sql" ] || { say "ERROR: That file isn't a Syllabrary backup (no database.sql inside)." >&2; return 1; }
}

# load_database WORKDIR: replace the whole database with WORKDIR/database.sql. The app is
# stopped first. The database is emptied completely, so tables a newer version added
# don't linger when going back to an older backup.
load_database() {
  local work="$1"
  dc up -d db
  for _ in $(seq 1 30); do dc exec -T db pg_isready -U syllabrary >/dev/null 2>&1 && break; sleep 2; done
  dc stop app >/dev/null 2>&1 || true
  dc exec -T db psql -U syllabrary -d syllabrary -v ON_ERROR_STOP=1 -q \
    -c "SET client_min_messages = warning" -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public" >/dev/null \
    || return 1
  dc exec -T db psql -U syllabrary -d syllabrary -v ON_ERROR_STOP=1 -q < "$work/database.sql" >/dev/null
}

# What this copy of Syllabrary is: the release (or commit) and its newest database migration.
version_info() {
  local version migration
  version="$(git -C "$HERE" describe --tags --always --dirty 2>/dev/null || echo unknown)"
  migration="$(find "$HERE/syllabrary/migrations" -maxdepth 1 -name '0*.py' 2>/dev/null | sort | tail -n 1)"
  migration="$(basename "${migration:-unknown}" .py)"
  printf 'version=%s\nmigration=%s\n' "$version" "$migration"
}

# compare_versions FILE: warn when a backup was made by a different version than this one.
compare_versions() {
  local saved="$1" theirs ours their_mig our_mig
  if [ ! -f "$saved" ]; then
    note "This backup doesn't say which Syllabrary version made it (it is older than this check)."
    return 0
  fi
  theirs="$(sed -n 's/^version=//p' "$saved")"; their_mig="$(sed -n 's/^migration=//p' "$saved")"
  ours="$(version_info | sed -n 's/^version=//p')"; our_mig="$(version_info | sed -n 's/^migration=//p')"
  if [ "$their_mig" != "$our_mig" ] || [ "$theirs" != "$ours" ]; then
    say ""
    say "WARNING: this backup was made by Syllabrary $theirs (database $their_mig)."
    say "         This server now runs $ours (database $our_mig)."
    if [ "$their_mig" \> "$our_mig" ]; then
      say "         The backup is from a NEWER version. Switch this server to that version first:"
      say "           sudo ./syllabrary.sh update --to ${theirs%%-*}"
      say "         then run this restore again. See Part 16 of docs/install/linux-docker.md."
      [ -t 0 ] || die "Not restoring a backup from a newer version without you there to confirm it."
    else
      say "         The backup is from an older version. That is fine: Syllabrary updates the"
      say "         restored database to this version when it starts."
    fi
    say ""
  fi
}

# restore_files WORKDIR: put back data/ and save the backup's settings beside .env.
restore_files() {
  local work="$1"
  if [ -f "$work/data.tar" ]; then
    tar -C "$HERE" -xf "$work/data.tar" || die "Putting back the data folder failed. The database is already restored."
    say "Data folder restored (files in the backup replaced the ones with the same name)."
  else
    note "This backup has no data folder in it."
  fi
  if [ -f "$work/settings.env" ]; then
    (umask 077 && cp "$work/settings.env" "$HERE/.env.from-backup")
    say ""
    say "The settings saved in the backup are in .env.from-backup. Your current .env was NOT changed."
    say "Compare them with:  diff .env .env.from-backup"
    say "Copy over any line you need (for example DJANGO_SECRET_KEY when moving to a new server),"
    say "then run: sudo ./syllabrary.sh restart"
  fi
}

cmd_schedule_jobs() {
  [ "$(id -u)" -eq 0 ] || die "Type sudo in front: sudo ./syllabrary.sh schedule-jobs"
  local sync="ask" updates="ask"
  while [ $# -gt 0 ]; do
    case "$1" in
      --with-sync) sync=yes ;; --without-sync) sync=no ;;
      --updates) [ $# -ge 2 ] || die "Say which mode: --updates all|fixes|security|off"; updates="$2"; shift ;;
      --updates=*) updates="${1#--updates=}" ;;
      # Older options, kept so existing instructions still work.
      --with-patches) updates=security ;; --without-patches) updates=off ;;
      *) die "Unknown option: $1" ;;
    esac
    shift
  done
  if [ -t 0 ] && [ -z "$BACKUP_OFFSITE_DEST" ]; then
    say "Backups are saved to $BACKUP_DIR on this server. If this server is lost,"
    say "they are lost with it. Each backup can also be copied somewhere else as it"
    say "is made: a mounted folder (another disk, an SMB or NFS share), or an rclone"
    say "remote such as offsite:syllabrary-backups (cloud storage; see rclone.org)."
    ask "Copy backups where? (a folder, an rclone remote, or blank to skip)" ""
    if [ -n "$REPLY" ]; then
      BACKUP_OFFSITE_DEST="$REPLY"
      [ ! -f "$ENV_FILE" ] || env_set BACKUP_OFFSITE_DEST "$BACKUP_OFFSITE_DEST"
      say "Each backup will be copied to $BACKUP_OFFSITE_DEST from now on."
    fi
    say ""
  fi
  if [ "$sync" = ask ]; then
    say "Every night at 1:30 AM this server will back up Syllabrary to $BACKUP_DIR"
    say "(keeping the newest $BACKUP_KEEP), every hour it will check Syllabrary's health"
    say "and email administrators about problems (once email is set up), and on the"
    say "first of each month it will restore the newest backup into a scratch database"
    say "to prove the backups work."
    say ""
    say "Should it also load the course schedule from your SIS every night at 2:15 AM?"
    say "Say yes once the schedule settings work (sudo ./syllabrary.sh sync)."
    if yes_no "Nightly schedule sync" "no"; then sync=yes; else sync=no; fi
  fi
  if [ "$updates" = ask ]; then
    local current; current="$(env_get AUTO_UPDATES)"
    say ""
    say "How should this server keep Syllabrary up to date? Every Sunday at 3:30 AM it will:"
    say "  all       install security patches, fix releases, and new feature releases once"
    say "            they have been out a week and need no steps by hand (recommended)"
    say "  fixes     install security patches and fix releases only"
    say "  security  install security patches of the version you have, never a new version"
    say "  off       nothing (you run sudo ./syllabrary.sh update yourself)"
    say "Every update backs up first, runs the smoke test, puts everything back by itself"
    say "if the site stops working, and emails administrators what it did. A new major"
    say "version (2.0, 3.0) is never installed by itself."
    ask "Automatic updates" "${current:-all}"; updates="$REPLY"
  fi
  case "$updates" in
    all|fixes|security|off) ;;
    *) die "Automatic updates must be one of: all, fixes, security, off" ;;
  esac
  [ ! -f "$ENV_FILE" ] || env_set AUTO_UPDATES "$updates"
  {
    printf '# Syllabrary scheduled jobs, written by syllabrary.sh schedule-jobs. Times are server time.\n'
    printf 'SHELL=/bin/bash\nPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n'
    printf '30 1 * * * root %q backup >> %s 2>&1\n' "$HERE/syllabrary.sh" "$LOG_FILE"
    # Removes audit events older than AUDIT_RETENTION_DAYS (does nothing when it is 0).
    printf '50 1 * * * root %q manage prune_audit_log >> %s 2>&1\n' "$HERE/syllabrary.sh" "$LOG_FILE"
    # Every hour: email administrators if a sync or backup failed, the certificate is
    # expiring, or the audit trail was altered (see docs/site-health.md).
    printf '5 * * * * root %q manage check_health >> %s 2>&1\n' "$HERE/syllabrary.sh" "$LOG_FILE"
    if [ "$sync" = yes ]; then
      printf '15 2 * * * root %q sync >> %s 2>&1\n' "$HERE/syllabrary.sh" "$LOG_FILE"
    fi
    # Sundays: whatever AUTO_UPDATES allows. It also tells the Site check page which
    # release is newest, so it runs even when AUTO_UPDATES is off.
    printf '30 3 * * 0 root %q update --auto >> %s 2>&1\n' "$HERE/syllabrary.sh" "$LOG_FILE"
    # Monthly: restore the newest backup into a scratch database and check it.
    printf '40 4 1 * * root %q verify-backup >> %s 2>&1\n' "$HERE/syllabrary.sh" "$LOG_FILE"
  } > "$CRON_FILE"
  chmod 644 "$CRON_FILE"
  say "Scheduled (automatic updates: $updates). The jobs write what they did to $LOG_FILE"
  say "To change them later, run this command again. To see them: cat $CRON_FILE"
}

# The newest release tag (v1.2.3), or nothing when there are no releases yet.
# versionsort.suffix puts v1.0.0-alpha before v1.0.0.
newest_release() { release_tags | tail -n 1; }

UPDATE_STATE="$BACKUP_DIR/last-update.txt"

cmd_update() {
  need_docker; need_env
  local to="" patches_only=no
  while [ $# -gt 0 ]; do
    case "$1" in
      --to) to="${2:-}"; [ -n "$to" ] || die "Say which version: --to v1.2.3"; shift 2 ;;
      --to=*) to="${1#--to=}"; shift ;;
      --patches-only) patches_only=yes; shift ;;
      --auto) auto_update; return ;;
      *) die "Unknown option: $1 (try: sudo ./syllabrary.sh update --to v1.2.3)" ;;
    esac
  done
  # Security patches only: the newest build of the release already installed, never a new version.
  if [ "$patches_only" = yes ]; then
    refresh_image "$(git describe --tags --always 2>/dev/null)" || [ $? -le 11 ]
    return 0
  fi
  git rev-parse --git-dir >/dev/null 2>&1 || die "This folder wasn't downloaded with git, so update by downloading the new version by hand (see docs/install/linux-docker.md)."
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    git status --short --untracked-files=no
    die "Files that came with Syllabrary were changed on this server (listed above). Undo them with: sudo git checkout -- . and run update again. Put customizations in data/theme instead."
  fi
  say "Checking for new versions..."
  git fetch --tags --quiet origin || die "Download failed. Check this server's internet access and try again."
  local target
  if [ -n "$to" ]; then
    git rev-parse -q --verify "refs/tags/$to" >/dev/null || { say "Released versions:"; git -c versionsort.suffix=- tag -l 'v*' --sort=-v:refname | head -n 10; die "There is no version called $to."; }
    target="$to"
  else
    target="$(newest_release)"
    if [ -z "$target" ]; then
      note "No released versions yet, so this follows the newest code on the main branch,"
      note "which may include changes still being tested."
      target="origin/main"
    fi
  fi
  local before before_ref after
  before="$(git describe --tags --always 2>/dev/null)"
  before_ref="$(git rev-parse HEAD)"
  if [ "$before_ref" = "$(git rev-parse "$target^{commit}")" ]; then
    refresh_image "$before" || [ $? -le 11 ]
    return 0
  fi
  if git merge-base --is-ancestor "$target" HEAD 2>/dev/null; then
    say "WARNING: $target is OLDER than the version you have ($before)."
    say "Going back can leave the database ahead of the code. To undo an update, use"
    say "  sudo ./syllabrary.sh rollback"
    say "instead (it also puts back the database from before the update)."
    [ -t 0 ] || die "Going back to an older version needs you to confirm it: run this command yourself, not from a script."
    ask "Type yes to switch anyway" ""; [ "$REPLY" = "yes" ] || die "Nothing was changed."
  fi

  # 1. Back up. The automatic rollback needs this backup, so no backup, no update.
  say "Backing up first..."
  dc up -d db >/dev/null 2>&1 || true
  for _ in $(seq 1 30); do dc exec -T db pg_isready -U syllabrary >/dev/null 2>&1 && break; sleep 2; done
  LAST_BACKUP=""
  cmd_backup
  [ -n "$LAST_BACKUP" ] || die "The backup didn't finish, so nothing was updated."
  {
    printf 'before=%s\nbefore_ref=%s\nbackup=%s\ntarget=%s\nstarted=%s\n' \
      "$before" "$before_ref" "$LAST_BACKUP" "$target" "$(date '+%Y-%m-%d %H:%M:%S %Z')"
  } > "$UPDATE_STATE"

  # 2. Switch to the new version.
  if [ "$target" = "origin/main" ]; then
    if ! { git checkout -q main 2>/dev/null || git checkout -q -b main origin/main; }; then
      die "Couldn't switch to the main branch. Nothing was changed."
    fi
    git merge -q --ff-only origin/main || die "Couldn't download the newest code. Nothing was changed."
  else
    git -c advice.detachedHead=false checkout -q "$target" || die "Couldn't switch to $target. Nothing was changed."
  fi
  after="$(git describe --tags --always 2>/dev/null)"
  say "Switched from $before to $after."
  say "What changed (from CHANGELOG.md):"
  git diff "$before_ref" HEAD -- CHANGELOG.md 2>/dev/null | sed -n 's/^+\([^+]\)/  \1/p' | head -n 40 || true

  # 3. Newest patch of the database (and HTTPS) images: same major version, so it's safe.
  dc pull --quiet db >/dev/null 2>&1 || note "Couldn't check for a newer PostgreSQL image; keeping the current one."
  if [ -n "$(env_get COMPOSE_PROFILES)" ]; then dc pull --quiet caddy >/dev/null 2>&1 || true; fi

  # 4. Start it (this applies database updates) and run the smoke test.
  if start_app && verify_app; then
    printf 'finished=%s\nresult=ok\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" >> "$UPDATE_STATE"
    say ""
    say "Updated from $before to $after, and every check passed."
    say "If you find a problem later, undo this update with: sudo ./syllabrary.sh rollback"
    return 0
  fi

  # 5. It failed: put the old version and the database from before the update back.
  say ""
  say "The new version ($after) did not pass its checks. The last log lines:"
  dc logs --tail 30 app 2>/dev/null || true
  say ""
  say "Rolling back automatically to $before and the backup made just before the update..."
  printf 'finished=%s\nresult=rolled-back\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" >> "$UPDATE_STATE"
  if rollback_to "$before_ref" "$LAST_BACKUP"; then
    printf '\nERROR: %s\n' "The update to $after failed, and Syllabrary is back on $before with its data as it was. Nothing was lost. Please report what the log shows (SUPPORT.md)." >&2
    return 12
  fi
  die "The update failed AND the automatic rollback didn't finish. Follow \"Going back to an earlier version\" in docs/install/linux-docker.md, using the backup $LAST_BACKUP"
}

# The newest build of the version already installed: the published image's weekly
# rebuild, or (when this server builds its own) a fresh build with the newest base image
# and operating system packages. Never a new version, so no database changes.
# Exit codes (update --auto reads them): 0 new build installed; 10 already the
# newest build; 11 couldn't fetch or rebuild (nothing changed); 12 the new build
# failed its checks and the previous build is running again.
refresh_image() {
  set_image
  local old new
  old="$(image_id)"
  if [ "$USING_PUBLISHED" = yes ]; then
    dc pull --quiet app >/dev/null 2>&1 || { note "Couldn't reach $SYLLABRARY_IMAGE. Try again later."; return 11; }
  else
    say "Rebuilding the image on this server with the newest security fixes (a few minutes)..."
    dc build --pull --no-cache --quiet app >/dev/null || { note "The rebuild failed; the current image keeps running."; return 11; }
  fi
  new="$(image_id)"
  if [ -n "$old" ] && [ "$old" = "$new" ]; then
    say "You already have $1, with its newest security fixes. Nothing to do."
    return 10
  fi
  say "Installing the newest build of $1 (operating system and security fixes)..."
  if [ -n "$(dc ps --status running -q db 2>/dev/null)" ]; then cmd_backup; fi
  dc pull --quiet db >/dev/null 2>&1 || true
  if [ -n "$(env_get COMPOSE_PROFILES)" ]; then dc pull --quiet caddy >/dev/null 2>&1 || true; fi
  if dc up -d --no-build --remove-orphans && verify_app; then
    say "Done: $1 now runs its newest build, and every check passed."
    [ -z "$old" ] || docker image rm "$old" >/dev/null 2>&1 || true
    return 0
  fi
  if [ -n "$old" ]; then
    say "The new build didn't pass its checks. Going back to the previous build..."
    docker tag "$old" "$SYLLABRARY_IMAGE:$SYLLABRARY_TAG"
    if dc up -d --no-build --remove-orphans && verify_app; then
      printf '\nERROR: %s\n' "The new build failed its checks; the previous build is running again. Please report it (SUPPORT.md)." >&2
      return 12
    fi
  fi
  die "Syllabrary isn't passing its checks. See: sudo ./syllabrary.sh logs app"
}

# --- Automatic updates (update --auto, run every Sunday by schedule-jobs) -------
# What AUTO_UPDATES allows (docs/releases.md, Version numbers):
#   security  the newest build of the installed version (operating system fixes)
#   fixes     also fix releases: same MAJOR.MINOR and pre-release label (1.2.0 -> 1.2.1)
#   all       also feature releases of the same MAJOR version, once they have been out
#             AUTO_UPDATE_WAIT_DAYS days and their release notes have no "Upgrading"
#             steps to do by hand. A new MAJOR version is never installed automatically.
# Each run tells Syllabrary (manage.py record_update) what it found and did, for the
# Site check page, and emails administrators when it installed, held back or failed.

version_parts() {  # version_parts 1.2.3-alpha -> "1 2 3 alpha"
  local v="${1#v}" core label=""
  core="${v%%-*}"; [ "$core" = "$v" ] || label="${v#*-}"
  printf '%s %s %s %s' "$(cut -d. -f1 <<<"$core")" "$(cut -d. -f2 <<<"$core")" "$(cut -d. -f3 <<<"$core")" "$label"
}

release_age_days() {  # days since the release tag (or its commit) was made
  local made; made="$(git for-each-ref --format='%(creatordate:unix)' "refs/tags/$1" 2>/dev/null)"
  [ -n "$made" ] || { echo 0; return; }
  echo $(( ($(date +%s) - made) / 86400 ))
}

needs_manual_steps() {  # true when the release notes of tag $1 have an "Upgrading" part
  local v="${1#v}"
  git show "$1:CHANGELOG.md" 2>/dev/null | awk -v v="$v" '
    $0 ~ "^## \\[" v "\\]" {on=1; next}
    on && /^## \[/ {exit}
    on && /^### +Upgrading/ {found=1}
    END {exit !found}'
}

release_tags() { git -c versionsort.suffix=- tag -l 'v*' --sort=v:refname; }

# auto_target CURRENT MODE: the newest release the mode allows, or nothing.
# Walks the releases after CURRENT from oldest to newest and stops at the first one a
# person must handle (a new major version, steps by hand, a feature release the mode
# doesn't take, one that is too new), so it never skips past steps someone must do.
# Sets AUTO_TARGET to that release (or empty) and AUTO_HELD to a sentence about
# the first release it stopped at, if any.
auto_target() {
  local current="$1" mode="$2" tag found=no target="" cmaj cmin cpat clab tmaj tmin tpat tlab wait age
  AUTO_HELD=""
  read -r cmaj cmin cpat clab <<<"$(version_parts "$current")"
  wait="$(env_get AUTO_UPDATE_WAIT_DAYS)"; case "$wait" in ''|*[!0-9]*) wait=7 ;; esac
  while read -r tag; do
    [ -n "$tag" ] || continue
    if [ "$found" = no ]; then [ "${tag#v}" != "$current" ] || found=yes; continue; fi
    read -r tmaj tmin tpat tlab <<<"$(version_parts "$tag")"
    if [ "$tmaj" != "$cmaj" ]; then
      AUTO_HELD="$tag is a new major version, so it is never installed automatically. Read its release notes, then run: sudo ./syllabrary.sh update --to $tag"
      break
    fi
    if needs_manual_steps "$tag"; then
      AUTO_HELD="$tag has steps to do by hand (\"Upgrading\" in its release notes), so it wasn't installed automatically. Do them, then run: sudo ./syllabrary.sh update --to $tag"
      break
    fi
    if [ "$tmin" = "$cmin" ] && [ "$tlab" = "$clab" ]; then
      target="$tag"; continue   # a fix release: fixes and all take it at once
    fi
    if [ "$mode" != all ]; then
      AUTO_HELD="$tag is a feature release, and automatic updates are set to $mode. Install it with: sudo ./syllabrary.sh update --to $tag"
      break
    fi
    age="$(release_age_days "$tag")"
    if [ "$age" -lt "$wait" ]; then
      AUTO_HELD="$tag came out $age day(s) ago; it will be installed once it has been out $wait days."
      break
    fi
    target="$tag"
  done <<<"$(release_tags)"
  AUTO_TARGET="$target"
}

# record_update RESULT FROM TO NEWEST MODE NOTE: tell Syllabrary, email administrators,
# and keep a copy in backups/last-update-report.txt that survives even when the site
# is down. (Not last-update.txt: that is the rollback ledger, UPDATE_STATE.)
record_update() {
  mkdir -p "$BACKUP_DIR"
  printf 'date=%s result=%s from=%s to=%s newest=%s mode=%s note=%s\n' \
    "$(date -u '+%Y-%m-%d %H:%M UTC')" "$1" "$2" "$3" "$4" "$5" "$6" > "$BACKUP_DIR/last-update-report.txt" 2>/dev/null || true
  if ! app_running; then
    note "Syllabrary isn't running, so this update report ($1) couldn't be emailed. It is saved in $BACKUP_DIR/last-update-report.txt."
    return 0
  fi
  dc exec -T app python manage.py record_update --result "$1" --from "$2" --to "$3" \
    --newest "$4" --mode "$5" --note "$6" --email 2>&1 | sed 's/^/  /' || true
}

auto_update() {
  need_docker; need_env
  local mode current newest target log rc before after tail_note
  mode="$(env_get AUTO_UPDATES)"
  # Before AUTO_UPDATES existed, the Sunday job installed security patches only.
  [ -n "$mode" ] || mode=security
  case "$mode" in all|fixes|security|off) ;; *) mode=security; note "AUTO_UPDATES in .env isn't all, fixes, security or off; using security." ;; esac
  say "=== Automatic update check, $(date '+%Y-%m-%d %H:%M %Z') (AUTO_UPDATES=$mode) ==="
  current="$(release_tag)"
  if git rev-parse --git-dir >/dev/null 2>&1; then
    git fetch --tags --quiet origin 2>/dev/null || note "Couldn't check for new versions (no internet access to GitHub?)."
  fi
  newest="$(newest_release)"; newest="${newest#v}"
  before="$(git describe --tags --always 2>/dev/null || echo unknown)"
  if [ "$mode" = off ]; then
    say "Automatic updates are off. Newest release: ${newest:-none}; this server has $before."
    record_update off "$before" "$before" "$newest" "$mode" ""
    return 0
  fi
  target=""; AUTO_TARGET=""; AUTO_HELD=""
  if [ -z "$current" ]; then
    note "This server isn't on a release (it runs $before), so only security patches are installed."
  elif [ "$mode" != security ]; then
    auto_target "$current" "$mode"
    target="$AUTO_TARGET"
  else
    [ -z "$newest" ] || [ "$newest" = "$current" ] || AUTO_HELD="Version $newest is available; automatic updates are set to security patches only. Install it with: sudo ./syllabrary.sh update --to v$newest"
  fi
  log="$(mktemp)"
  if [ -n "$target" ]; then
    say "Installing $target..."
    rc=0; ( cmd_update --to "$target" ) > "$log" 2>&1 || rc=$?
    cat "$log"
    tail_note="$(tail -n 5 "$log" | tr '\n' ' ')"
    after="$(git describe --tags --always 2>/dev/null || echo unknown)"
    case "$rc" in
      0)  record_update installed "$before" "$after" "$newest" "$mode" "$AUTO_HELD" ;;
      12) record_update rolled-back "$before" "${target#v}" "$newest" "$mode" "$tail_note" ;;
      *)  record_update failed "$before" "${target#v}" "$newest" "$mode" "$tail_note" ;;
    esac
  else
    rc=0; ( refresh_image "$before" ) > "$log" 2>&1 || rc=$?
    cat "$log"
    tail_note="$(tail -n 5 "$log" | tr '\n' ' ')"
    case "$rc" in
      0)  record_update patched "$before" "$before" "$newest" "$mode" "$AUTO_HELD" ;;
      10) if [ -n "$AUTO_HELD" ]; then
            record_update held "$before" "$before" "$newest" "$mode" "$AUTO_HELD"
          else
            record_update current "$before" "$before" "$newest" "$mode" ""
          fi ;;
      11) record_update current "$before" "$before" "$newest" "$mode" "Couldn't fetch this week's build (no access to the image registry); it will be tried again next Sunday. $AUTO_HELD" ;;
      12) record_update rolled-back "$before" "$before" "$newest" "$mode" "$tail_note" ;;
      *)  record_update failed "$before" "$before" "$newest" "$mode" "$tail_note" ;;
    esac
  fi
  rm -f "$log"
  return 0
}

# rollback_to GIT_REF BACKUP_FILE: put back that version and that database.
rollback_to() {
  local ref="$1" backup="$2" work
  git -c advice.detachedHead=false checkout -q "$ref" || { say "Couldn't switch the code back to $ref."; return 1; }
  work="$(mktemp -d)"
  unpack_backup "$backup" "$work" || { rm -rf "$work"; return 1; }
  load_database "$work" || { rm -rf "$work"; say "Putting the database back failed."; return 1; }
  rm -rf "$work"
  say "Database put back from $(basename "$backup")."
  start_app && verify_app
}

cmd_rollback() {
  need_docker; need_env
  [ -f "$UPDATE_STATE" ] || die "There is no update to undo on this server (no $UPDATE_STATE)."
  local before before_ref backup started result
  before="$(sed -n 's/^before=//p' "$UPDATE_STATE")"; before_ref="$(sed -n 's/^before_ref=//p' "$UPDATE_STATE")"
  backup="$(sed -n 's/^backup=//p' "$UPDATE_STATE")"; started="$(sed -n 's/^started=//p' "$UPDATE_STATE")"
  result="$(sed -n 's/^result=//p' "$UPDATE_STATE" | tail -n 1)"
  [ "$result" != "rolled-back" ] || die "The last update was already rolled back automatically. Nothing to undo."
  [ -f "$backup" ] || die "The backup made before the last update is gone ($backup), so it can't be undone this way. See \"Going back to an earlier version\" in docs/install/linux-docker.md."
  say "This undoes the update made $started:"
  say "  code goes back to $before"
  say "  the database goes back to the backup made just before the update"
  say "  ($(basename "$backup"))."
  say "Anything faculty or administrators changed since $started is LOST from the site,"
  say "but a safety backup of the current database is made first, so nothing is gone for good."
  if [ -t 0 ]; then ask "Type yes to continue" ""; [ "$REPLY" = "yes" ] || die "Nothing was changed."; fi
  say "Making a safety backup of the current data first..."
  cmd_backup
  if rollback_to "$before_ref" "$backup"; then
    printf 'result=rolled-back\nrolled_back=%s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" >> "$UPDATE_STATE"
    say "Rolled back: Syllabrary is on $before again, and every check passed."
    say "The safety backup of the data from before the rollback is $LAST_BACKUP"
    return 0
  fi
  die "The rollback didn't finish. See \"Going back to an earlier version\" in docs/install/linux-docker.md."
}

# Set up single sign-on by answering a few questions. Writes the SSO_* settings,
# prints exactly what to register with the identity team, restarts and says how
# to test. Microsoft Entra ID gets its own shortcuts; any OpenID Connect
# provider works; SAML is pointed at the guide (it needs files, not answers).
cmd_sso() {
  need_env
  [ -t 0 ] || die "sso asks questions, so run it yourself in a terminal. To script it, set the SSO_* lines in .env (docs/single-sign-on.md)."
  local host protocol issuer client_id secret domains expires current
  host="$(first_host)"; [ -n "$host" ] && [ "$host" != "localhost" ] || host="syllabus.example.edu"
  current="$(env_get SSO_PROTOCOL)"
  say "Single sign-on lets people use their institutional account (and its MFA)"
  say "instead of a Syllabrary password. Full guide: docs/single-sign-on.md"
  [ -z "$current" ] || say "(Single sign-on is set up already ($current). Your answers replace those settings; press Ctrl-C to keep them.)"
  say ""
  say "Which kind? Your identity team knows. Microsoft Entra ID, Okta, Google and"
  say "Keycloak all do \"oidc\" (OpenID Connect); \"saml\" is the older standard."
  ask "Kind (oidc/saml)" "${current:-oidc}"; protocol="$REPLY"
  case "$protocol" in
    saml)
      say ""
      say "SAML needs your identity team's metadata (an XML address or file) rather than"
      say "answers typed here. Follow docs/single-sign-on.md step 3 (SAML); give your"
      say "identity team this address for responses:"
      say "  ACS: https://$host/sso/saml/campus/acs/"
      say "When they tell you the signing certificate's expiry date, record it so the"
      say "Site check page warns before sign-in breaks:"
      ask "Certificate expires (YYYY-MM-DD, blank to skip)" ""
      [ -z "$REPLY" ] || env_set SSO_SECRET_EXPIRES "$REPLY"
      return 0
      ;;
    oidc) ;;
    *) die "Answer oidc or saml." ;;
  esac
  say ""
  say "Register Syllabrary with your identity provider first. For Microsoft Entra ID:"
  say "  1. entra.microsoft.com  >  App registrations  >  New registration"
  say "  2. Name: Syllabrary. Supported account types: this organization only."
  say "  3. Platform: Web. Redirect URI (exactly, with the ending /):"
  say "       https://$host/sso/oidc/campus/login/callback/"
  say "  4. After it is created: Certificates & secrets  >  New client secret."
  say "     Copy the secret VALUE right away (it is shown once) and note its expiry."
  say "  5. You need: the Directory (tenant) ID and the Application (client) ID,"
  say "     both on the app's Overview page, and that secret value."
  say "For Okta, Google or another provider, create an OIDC web application with the"
  say "same redirect URI; you need its issuer address, client ID and client secret."
  say ""
  ask "Microsoft Entra tenant ID (or, for another provider, the full issuer address)" ""
  issuer="$REPLY"
  [ -n "$issuer" ] || die "Nothing was changed."
  case "$issuer" in
    http://*|https://*) ;;
    *) issuer="https://login.microsoftonline.com/$issuer/v2.0" ;;
  esac
  ask "Application (client) ID" ""; client_id="$REPLY"
  [ -n "$client_id" ] || die "Nothing was changed."
  printf 'Client secret (typing stays hidden): '
  read -rs secret; printf '\n'
  [ -n "$secret" ] || die "Nothing was changed."
  say ""
  say "Only people whose email is at your institution should be able to sign in."
  ask "Allowed email domain(s), comma-separated" "${host#*.}"
  domains="$REPLY"
  [ -n "$domains" ] || die "An allowed domain is needed. (To really allow every domain, set SSO_ALLOW_ANY_DOMAIN=true in .env yourself.)"
  ask "When does the client secret expire? (YYYY-MM-DD, on the secret's page; blank to skip the warning)" ""
  expires="$REPLY"
  env_set SSO_PROTOCOL oidc
  env_set SSO_OIDC_ISSUER "$issuer"
  env_set SSO_OIDC_CLIENT_ID "$client_id"
  env_set SSO_OIDC_CLIENT_SECRET "$secret"
  env_set SSO_ALLOWED_EMAIL_DOMAINS "$domains"
  [ -z "$expires" ] || env_set SSO_SECRET_EXPIRES "$expires"
  say ""
  say "Settings written. Restarting Syllabrary..."
  cmd_restart
  say ""
  say "Test it now, BEFORE telling anyone: open https://$host/ in a private browser"
  say "window and use the new sign-in button. If it fails, the fixes for every common"
  say "error are in docs/single-sign-on.md (Troubleshooting); your password sign-in"
  say "still works throughout."
  say "Once it works, consider limiting passwords to administrators only:"
  say "  set LOCAL_LOGIN=admins-only in .env, then sudo ./syllabrary.sh restart"
}

# Collect what a helper needs to see into one file: versions, container state,
# recent logs, health results, the update ledger, and the settings WITH EVERY
# SECRET REMOVED. Logs can still name people (sign-ins, email addresses), so
# read the file before sending it anywhere.
cmd_support_bundle() {
  need_docker
  local work out stamp
  stamp="$(date +%Y-%m-%d-%H%M)"
  work="$(mktemp -d)"
  out="$HERE/support-bundle-$stamp.tar.gz"
  {
    printf 'Syllabrary support bundle, made %s on %s\n\n' "$(date)" "$(hostname)"
    version_info
    printf '\nuname: %s\n' "$(uname -a)"
    printf 'docker: %s\n' "$(docker --version 2>/dev/null || echo 'not installed')"
    printf '\nDisk space:\n'; df -h "$HERE" 2>/dev/null || true
    printf '\nMemory:\n'; free -h 2>/dev/null || true
  } > "$work/system.txt"
  dc ps > "$work/containers.txt" 2>&1 || true
  for part in app db caddy; do
    dc logs --tail 400 "$part" > "$work/log-$part.txt" 2>&1 || true
  done
  if [ -f "$ENV_FILE" ]; then
    sed -E 's/^([A-Za-z0-9_]*(SECRET|PASSWORD|PASSPHRASE|TOKEN|KEY)[A-Za-z0-9_]*)=.+/\1=[hidden]/' "$ENV_FILE" > "$work/settings-redacted.env"
  fi
  [ ! -f "$CRON_FILE" ] || cp "$CRON_FILE" "$work/scheduled-jobs.txt"
  [ ! -f "$UPDATE_STATE" ] || cp "$UPDATE_STATE" "$work/last-update.txt"
  [ ! -f "$BACKUP_DIR/last-update-report.txt" ] || cp "$BACKUP_DIR/last-update-report.txt" "$work/last-update-report.txt"
  ls -lt "$BACKUP_DIR"/syllabrary-*.tar.gz* > "$work/backups.txt" 2>&1 || true
  if app_running; then
    dc exec -T app python manage.py check_health --no-email > "$work/health.txt" 2>&1 || true
    dc exec -T app python manage.py smoke_test > "$work/smoke-test.txt" 2>&1 || true
  else
    printf 'The app was not running when this bundle was made.\n' > "$work/health.txt"
  fi
  tar -C "$work" -czf "$out" .
  rm -rf "$work"
  say "Support bundle saved: $out ($(du -h "$out" | cut -f1))"
  say ""
  say "It holds NO passwords or secrets (they are replaced with [hidden]), but the"
  say "logs can mention people's names and addresses. Open it and look before you"
  say "send it: tar -tzf $(basename "$out") lists the files inside."
  say "Attach it when you ask for help: https://github.com/mrothlis/syllabrary/issues"
}

cmd_uninstall() {
  need_docker
  say "This deletes Syllabrary's containers, its database and its HTTPS certificates"
  say "from this server. Backups in $BACKUP_DIR and this folder are left for you to delete."
  ask "Type DELETE (capitals) to continue" ""
  [ "$REPLY" = "DELETE" ] || die "Nothing was changed."
  if [ -f "$ENV_FILE" ]; then
    COMPOSE_PROFILES=https dc down -v --rmi local --remove-orphans || true
  else
    docker compose --env-file /dev/null down -v --rmi local --remove-orphans || true
  fi
  rm -f "$CRON_FILE"
  say ""
  say "Syllabrary is removed from Docker. To finish:"
  say "  1. Copy any backups you want to keep off this server, from $BACKUP_DIR"
  say "  2. Delete this folder:  cd / && sudo rm -rf $HERE"
}

cmd_check() {
  say "Checking Syllabrary..."
  say ""
  if ! command -v docker >/dev/null 2>&1; then bad "Docker is not installed. Fix: sudo ./syllabrary.sh install-docker"; summary; return; fi
  if ! docker info >/dev/null 2>&1; then
    if [ "$(id -u)" -ne 0 ]; then bad "Can't reach Docker. Run this with sudo in front."; else bad "Docker isn't running. Fix: sudo systemctl start docker"; fi
    summary; return
  fi
  ok "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null) is running"
  if [ ! -f "$ENV_FILE" ]; then bad "No settings file (.env). Fix: sudo ./syllabrary.sh configure"; summary; return; fi
  ok "Settings file .env exists"

  local key; key="$(env_get DJANGO_SECRET_KEY)"
  case "$key" in ""|change-me*) bad "DJANGO_SECRET_KEY isn't set. Fix: sudo ./syllabrary.sh configure" ;;
    *) if [ "${#key}" -lt 32 ]; then bad "DJANGO_SECRET_KEY is too short. Fix: sudo ./syllabrary.sh configure"; else ok "Secret key is set"; fi ;;
  esac
  [ "$(env_get DJANGO_DEBUG)" = "true" ] && bad "DJANGO_DEBUG is true. Set it to false in .env, then restart."
  local pw url; pw="$(env_get POSTGRES_PASSWORD)"; url="$(env_get DATABASE_URL)"
  case "$url" in
    *"@db:5432/"*) case "$url" in *":$pw@db:5432/"*) ok "Database password matches in both places" ;;
                     *) bad "POSTGRES_PASSWORD and the password inside DATABASE_URL differ in .env. Make them the same." ;; esac ;;
    *) note "Using an outside database: ${url%%://*}://..." ;;
  esac

  local svc
  for svc in db app; do
    if [ -n "$(dc ps --status running -q "$svc" 2>/dev/null)" ]; then ok "The $svc container is running"
    else bad "The $svc container isn't running. Fix: sudo ./syllabrary.sh start (then: sudo ./syllabrary.sh logs $svc)"; fi
  done
  if [ -n "$(env_get COMPOSE_PROFILES)" ]; then
    if [ -n "$(dc ps --status running -q caddy 2>/dev/null)" ]; then ok "The caddy (HTTPS) container is running"
    else bad "The caddy (HTTPS) container isn't running. Fix: sudo ./syllabrary.sh start (then: sudo ./syllabrary.sh logs caddy)"; fi
  fi

  if app_running; then
    if wait_for_app_once; then ok "Syllabrary answers web requests"; else bad "Syllabrary isn't answering. See: sudo ./syllabrary.sh logs app"; fi
    local pending
    pending="$(dc exec -T app python manage.py showmigrations --plan 2>/dev/null | grep -c '\[ \]' || true)"
    if [ "${pending:-0}" = "0" ]; then ok "Database is up to date"; else bad "$pending database updates are waiting. Fix: sudo ./syllabrary.sh restart"; fi
    local counts
    counts="$(dc exec -T app python manage.py shell -c "
from django.contrib.auth import get_user_model
from syllabrary.models import SyllabusTemplate, Term, Section
print(get_user_model().objects.filter(is_superuser=True).count(), SyllabusTemplate.objects.filter(is_default=True).count(), Term.objects.count(), Section.objects.count())" 2>/dev/null | tail -n 1 || true)"
    if [ -n "$counts" ]; then
      set -- $counts
      if [ "$1" -gt 0 ]; then ok "$1 administrator login(s)"; else bad "No administrator yet. Fix: sudo ./syllabrary.sh create-admin"; fi
      if [ "$2" -gt 0 ]; then ok "A default syllabus template is set"; else bad "No default syllabus template. Fix: sudo ./syllabrary.sh manage load_starter_template"; fi
      if [ "$4" -gt 0 ]; then ok "Schedule loaded: $3 term(s), $4 section(s)"; else note "No course schedule loaded yet (see docs/install/linux-docker.md, Part 9)"; fi
      if [ "$(env_get SIS_ADAPTER)" = "csv" ] || [ -z "$(env_get SIS_ADAPTER)" ]; then
        note "The schedule isn't connected live to your SIS yet (SIS_ADAPTER=csv, the file fallback). Best: read-only views or Banner class search (docs/install/linux-docker.md, Part 9.1)"
      fi
    fi
  fi

  local host; host="$(env_get SITE_ADDRESS)"
  if [ -n "$(env_get COMPOSE_PROFILES)" ] && [ -n "$host" ] && command -v curl >/dev/null 2>&1; then
    local opts=(-s -o /dev/null -w '%{http_code}' --max-time 15 --resolve "$host:443:127.0.0.1")
    local code; code="$(curl "${opts[@]}" "https://$host/" 2>/dev/null || true)"
    if [ "$code" = "200" ]; then
      ok "https://$host works, with a trusted certificate"
    else
      code="$(curl -k "${opts[@]}" "https://$host/" 2>/dev/null || true)"
      if [ "$code" = "200" ] && [ "$(env_get HTTPS_MODE)" = "test-certificate" ]; then
        ok "https://$host works (test certificate: browsers will show a warning)"
      elif [ "$code" = "200" ] && [ "$(env_get HTTPS_MODE)" = "own-certificate" ]; then
        note "https://$host works, but this server doesn't trust its certificate. That's fine if your institution uses its own certificate authority; otherwise make sure certificate.pem includes the intermediate certificates."
      elif [ "$code" = "200" ]; then
        bad "https://$host answers, but its certificate isn't trusted yet. See: sudo ./syllabrary.sh logs caddy"
      else
        bad "https://$host doesn't answer on this server. See: sudo ./syllabrary.sh logs caddy"
      fi
    fi
  fi

  local free; free="$(df -Pk "$HERE" | awk 'NR==2 {print int($4/1024/1024)}')"
  if [ "${free:-0}" -ge 2 ]; then ok "${free} GB of disk space free"; else bad "Less than 2 GB of disk space free. Delete old backups or add disk."; fi
  if [ -f "$CRON_FILE" ]; then ok "Nightly jobs are scheduled ($CRON_FILE)"; else note "No nightly backup is scheduled yet. Fix: sudo ./syllabrary.sh schedule-jobs"; fi
  if [ -f "$CRON_FILE" ] && ! grep -q check_health "$CRON_FILE"; then note "The hourly health check isn't scheduled (older setup). Fix: sudo ./syllabrary.sh schedule-jobs"; fi
  if [ -z "$(env_get EMAIL_HOST)" ]; then note "Email isn't set up, so nobody is told about problems. See docs/site-health.md"; fi
  local newest; newest="$(ls -1t "$BACKUP_DIR"/syllabrary-*.tar.gz* 2>/dev/null | head -n 1 || true)"
  if [ -n "$newest" ]; then ok "Newest backup: $(basename "$newest")"; else note "No backups yet. Make one: sudo ./syllabrary.sh backup"; fi
  summary
}

wait_for_app_once() {
  local code
  code="$(dc exec -T app python -c "import urllib.request
try:
    print(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/', headers={'Host': 'localhost', 'X-Forwarded-Proto': 'https'}), timeout=10).status)
except Exception as e:
    print(getattr(e, 'code', 0))" 2>/dev/null || true)"
  [ "$code" = "200" ]
}

summary() {
  say ""
  if [ "$PROBLEMS" -eq 0 ]; then say "Everything checked is working."; else say "$PROBLEMS problem(s) found. Each line above says how to fix it."; return 1; fi
}

# --- main ------------------------------------------------------------------

[ -n "$BACKUP_KEEP" ] || BACKUP_KEEP="$(env_get BACKUP_KEEP)"
case "$BACKUP_KEEP" in ''|*[!0-9]*) BACKUP_KEEP=14 ;; esac
[ -n "$BACKUP_PASSPHRASE_FILE" ] || BACKUP_PASSPHRASE_FILE="$(env_get BACKUP_PASSPHRASE_FILE)"
[ -n "$BACKUP_OFFSITE_DEST" ] || BACKUP_OFFSITE_DEST="$(env_get BACKUP_OFFSITE_DEST)"
UPDATE_STATE="$BACKUP_DIR/last-update.txt"
set_image

CMD="${1:-help}"
shift || true
case "$CMD" in
  help|-h|--help) usage ;;
  install-docker) cmd_install_docker "$@" ;;
  configure)      cmd_configure "$@" ;;
  start)          cmd_start ;;
  stop)           cmd_stop ;;
  restart)        cmd_restart ;;
  status)         cmd_status ;;
  logs)           cmd_logs "$@" ;;
  check)          cmd_check ;;
  create-admin)   cmd_create_admin ;;
  manage)         cmd_manage "$@" ;;
  sync)           cmd_sync "$@" ;;
  demo)           cmd_demo ;;
  backup)         cmd_backup ;;
  verify-backup)  cmd_verify_backup "$@" ;;
  restore)        cmd_restore "$@" ;;
  schedule-jobs)  cmd_schedule_jobs "$@" ;;
  update)         cmd_update "$@" ;;
  rollback)       cmd_rollback ;;
  smoke-test)     cmd_smoke_test "$@" ;;
  sso)            cmd_sso ;;
  support-bundle) cmd_support_bundle ;;
  uninstall)      cmd_uninstall ;;
  *) usage; die "Unknown command: $CMD" ;;
esac; exit "$?"  # on the same line, so an update that replaces this file can't run stray lines
