#!/usr/bin/env bash
# Install, update or remove Syllabrary as a Linux service, WITHOUT Docker:
# Python virtual environment + gunicorn under systemd + nginx in front.
# For Ubuntu 22.04/24.04 and Debian 12/13 (Python 3.10 or newer). Full instructions:
# docs/install/linux-service.md
#
#   sudo deploy/linux/syllabrary-service.sh install
#   sudo deploy/linux/syllabrary-service.sh update [--to vX.Y.Z]   (rolls back by itself if it fails)
#   sudo deploy/linux/syllabrary-service.sh rollback                 (undo the last update)
#   sudo deploy/linux/syllabrary-service.sh smoke-test
#   sudo deploy/linux/syllabrary-service.sh status
#   sudo deploy/linux/syllabrary-service.sh backup
#   sudo deploy/linux/syllabrary-service.sh verify-backup [FILE]   (restore test, scratch database)
#   sudo deploy/linux/syllabrary-service.sh restore backups/FILE [--with-files]
#   sudo deploy/linux/syllabrary-service.sh sso
#   sudo deploy/linux/syllabrary-service.sh support-bundle
#   sudo deploy/linux/syllabrary-service.sh uninstall
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VENV="$APP_DIR/venv"
ENV_FILE="$APP_DIR/.env"
SVC_USER="syllabrary"
UNIT="/etc/systemd/system/syllabrary.service"
SYNC_UNIT="/etc/systemd/system/syllabrary-sync.service"
SYNC_TIMER="/etc/systemd/system/syllabrary-sync.timer"
BACKUP_UNIT="/etc/systemd/system/syllabrary-backup.service"
BACKUP_TIMER="/etc/systemd/system/syllabrary-backup.timer"
HEALTH_UNIT="/etc/systemd/system/syllabrary-health.service"
HEALTH_TIMER="/etc/systemd/system/syllabrary-health.timer"
VERIFY_UNIT="/etc/systemd/system/syllabrary-verify.service"
VERIFY_TIMER="/etc/systemd/system/syllabrary-verify.timer"
BACKUP_DIR="$APP_DIR/backups"
NGINX_SITE="/etc/nginx/sites-available/syllabrary"
MANAGE_BIN="/usr/local/bin/syllabrary-manage"

say() { printf '%s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
ask() {  # ask PROMPT DEFAULT -> REPLY
  if [ -n "${2:-}" ]; then printf '%s [%s]: ' "$1" "$2"; else printf '%s: ' "$1"; fi
  read -r REPLY || REPLY=""
  [ -n "$REPLY" ] || REPLY="${2:-}"
}
env_get() { [ -f "$ENV_FILE" ] && sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 || true; }
env_set() {  # env_set NAME VALUE: change that line in .env, or add it at the end
  local tmp
  tmp="$(mktemp)"
  { grep -v "^$1=" "$ENV_FILE" || true; printf '%s=%s\n' "$1" "$2"; } > "$tmp"
  cat "$tmp" > "$ENV_FILE"; rm -f "$tmp"
  chown root:"$SVC_USER" "$ENV_FILE" 2>/dev/null || true
  chmod 640 "$ENV_FILE"
}
server_tz() {  # the server's own time zone name, or UTC
  local z
  z="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
  [ -n "$z" ] || z="$(readlink /etc/localtime 2>/dev/null | sed -n 's|.*/zoneinfo/||p' || true)"
  printf '%s' "${z:-UTC}"
}
random_string() {
  local s=""
  while [ "${#s}" -lt "$1" ]; do s="$s$(head -c 512 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9')"; done
  printf '%s' "${s:0:$1}"
}
manage() { (cd "$APP_DIR" && sudo -u "$SVC_USER" "$VENV/bin/python" manage.py "$@"); }

need_root() { [ "$(id -u)" -eq 0 ] || die "Type sudo in front: sudo $0 ${CMD:-}"; }

install_packages() {
  local db="$1"
  say "Installing system packages (a few minutes)..."
  apt-get update
  apt-get install -y python3 python3-venv python3-dev nginx certbot python3-certbot-nginx git curl
  case "$db" in
    local) apt-get install -y postgresql ;;
    sqlserver) apt-get install -y unixodbc ;;
    mysql) apt-get install -y default-libmysqlclient-dev build-essential pkg-config ;;
  esac
  python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || die "Python 3.10 or newer is needed; this system has $(python3 --version). Use Ubuntu 22.04 LTS or Debian 12 or newer."
}

install_python() {
  local url; url="$(env_get DATABASE_URL)"
  say "Installing Syllabrary's Python packages..."
  [ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
  "$VENV/bin/pip" install --upgrade pip >/dev/null
  # Exact versions with checksums: the same packages CI tests and Docker uses.
  "$VENV/bin/pip" install --require-hashes -r "$APP_DIR/requirements-lock.txt"
  case "$url" in
    mssql*) "$VENV/bin/pip" install -r "$APP_DIR/requirements-sqlserver.txt" ;;
    mysql*) "$VENV/bin/pip" install -r "$APP_DIR/requirements-mysql.txt" ;;
  esac
}

prepare_app() {
  mkdir -p "$APP_DIR/data/schedule" "$APP_DIR/data/import" "$APP_DIR/staticfiles"
  chown -R "$SVC_USER:$SVC_USER" "$APP_DIR/data" "$APP_DIR/staticfiles"
  chown "root:$SVC_USER" "$ENV_FILE"; chmod 640 "$ENV_FILE"
  say "Setting up the database..."
  manage migrate --noinput
  manage collectstatic --noinput >/dev/null
  manage setup_site
}

write_units() {
  cat > "$UNIT" <<EOF
[Unit]
Description=Syllabrary syllabus library
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$APP_DIR
ExecStart=$VENV/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3 --no-control-socket --access-logfile -
Restart=always
RestartSec=5
UMask=0027
# Hardening: the service can write only its data folder, sees no other
# users' files or devices, and can't gain privileges or load kernel modules.
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ReadWritePaths=$APP_DIR/data
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectKernelLogs=true
ProtectControlGroups=true
ProtectClock=true
ProtectHostname=true
RestrictSUIDSGID=true
RestrictRealtime=true
RestrictNamespaces=true
LockPersonality=true
CapabilityBoundingSet=
AmbientCapabilities=
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
SystemCallArchitectures=native

[Install]
WantedBy=multi-user.target
EOF
  cat > "$SYNC_UNIT" <<EOF
[Unit]
Description=Syllabrary: load the course schedule from the SIS

[Service]
Type=oneshot
User=$SVC_USER
WorkingDirectory=$APP_DIR
ExecStart=$VENV/bin/python manage.py sync_sis
EOF
  cat > "$SYNC_TIMER" <<'EOF'
[Unit]
Description=Syllabrary: nightly schedule sync

[Timer]
OnCalendar=*-*-* 02:15:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
  cat > "$BACKUP_UNIT" <<EOF
[Unit]
Description=Syllabrary: nightly backup, then remove audit events past their retention

[Service]
Type=oneshot
ExecStart=$APP_DIR/deploy/linux/syllabrary-service.sh backup
ExecStartPost=$MANAGE_BIN prune_audit_log
EOF
  cat > "$BACKUP_TIMER" <<'EOF'
[Unit]
Description=Syllabrary: nightly backup

[Timer]
OnCalendar=*-*-* 01:30:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
  cat > "$HEALTH_UNIT" <<EOF
[Unit]
Description=Syllabrary: health check, emailing administrators about problems

[Service]
Type=oneshot
User=$SVC_USER
WorkingDirectory=$APP_DIR
ExecStart=$VENV/bin/python manage.py check_health
EOF
  cat > "$HEALTH_TIMER" <<'EOF'
[Unit]
Description=Syllabrary: hourly health check

[Timer]
OnCalendar=*-*-* *:05:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
  cat > "$VERIFY_UNIT" <<EOF
[Unit]
Description=Syllabrary: restore the newest backup into a scratch database and check it

[Service]
Type=oneshot
ExecStart=$APP_DIR/deploy/linux/syllabrary-service.sh verify-backup
EOF
  cat > "$VERIFY_TIMER" <<'EOF'
[Unit]
Description=Syllabrary: monthly backup restore test

[Timer]
OnCalendar=*-*-01 04:40:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
  cat > "$MANAGE_BIN" <<EOF
#!/bin/sh
# Run a Syllabrary management command, e.g.: sudo syllabrary-manage createsuperuser
cd "$APP_DIR" && exec sudo -u $SVC_USER "$VENV/bin/python" manage.py "\$@"
EOF
  chmod 755 "$MANAGE_BIN"
  systemctl daemon-reload
}

write_nginx() {
  local host="$1" v6="    listen [::]:80;"
  [ -s /proc/net/if_inet6 ] || v6="    # (no IPv6 on this server)"
  cat > "$NGINX_SITE" <<EOF
# Syllabrary, written by syllabrary-service.sh. certbot adds the HTTPS lines.
server {
    listen 80;
$v6
    server_name $host;
    client_max_body_size 25m;
    # Don't advertise the nginx version. Syllabrary itself sends the security
    # headers (Content-Security-Policy, HSTS once DJANGO_HSTS_SECONDS is set, ...).
    server_tokens off;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 120s;
    }
}
EOF
  ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/syllabrary
  rm -f /etc/nginx/sites-enabled/default
  nginx -t
  systemctl enable --now nginx >/dev/null
  systemctl reload nginx
}

cmd_install() {
  need_root
  [ -f "$APP_DIR/manage.py" ] || die "Run this from inside the Syllabrary folder you downloaded."
  local host="" tz="" db="" url="" https=""
  say "Syllabrary setup (without Docker). Press Enter to accept the suggestion in [brackets]."
  say ""
  say "1. Web address people will use, without https:// (for example syllabus.example.edu)."
  ask "   Web address" "$(env_get DJANGO_ALLOWED_HOSTS | cut -d, -f1)"; host="${REPLY#https://}"; host="${host%%/*}"
  [ -n "$host" ] || die "A web address is needed."
  say ""
  say "2. Database:"
  say "   local      Install PostgreSQL on this server (simplest)"
  say "   existing   Use a database your IT department runs (PostgreSQL, SQL Server or MySQL)"
  ask "   Database" "$([ -n "$(env_get DATABASE_URL)" ] && echo existing || echo local)"; db="$REPLY"
  case "$db" in local|existing) ;; *) die "Type local or existing." ;; esac
  if [ "$db" = existing ]; then
    url="$(env_get DATABASE_URL)"
    if [ -z "$url" ]; then
      say "   Paste the database address (see docs/install/databases.md), for example"
      say "   postgres://LOGIN:PASSWORD@db.example.edu:5432/syllabrary"
      ask "   Database address" ""; url="$REPLY"
    fi
    [ -n "$url" ] || die "A database address is needed."
  fi
  say ""
  say "3. HTTPS:"
  say "   automatic  Free Let's Encrypt certificate (the address must be public, ports 80 and 443 open)"
  say "   later      Set it up later or with your own certificate (see the guide)"
  ask "   HTTPS" "automatic"; https="$REPLY"
  say ""
  ask "4. Time zone (such as America/Chicago or Europe/London)" "$(env_get TIME_ZONE | grep . || server_tz)"; tz="$REPLY"
  [ ! -d /usr/share/zoneinfo ] || [ -f "/usr/share/zoneinfo/$tz" ] || die "\"$tz\" isn't a time zone name."

  local kind="local"
  case "$url" in mssql*) kind=sqlserver ;; mysql*) kind=mysql ;; postgres*) kind=postgres ;; esac
  install_packages "$kind"
  id "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$SVC_USER"

  if [ "$db" = local ]; then
    local pw; pw="$(env_get POSTGRES_PASSWORD)"; [ -n "$pw" ] || pw="$(random_string 32)"
    systemctl enable --now postgresql >/dev/null
    if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='syllabrary'" | grep -q 1; then
      sudo -u postgres psql -q -c "CREATE ROLE syllabrary LOGIN PASSWORD '$pw'"
    fi
    sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='syllabrary'" | grep -q 1 \
      || sudo -u postgres createdb -O syllabrary syllabrary
    url="postgres://syllabrary:$pw@127.0.0.1:5432/syllabrary"
    POSTGRES_PASSWORD_LINE="POSTGRES_PASSWORD=$pw"
  else
    POSTGRES_PASSWORD_LINE=""
  fi

  local secret; secret="$(env_get DJANGO_SECRET_KEY)"
  case "$secret" in ""|change-me*) secret="$(random_string 64)" ;; esac
  # New installs encrypt their backups (they hold .env, the LTI key and CVs).
  local backup_lines="" passfile="$APP_DIR/backup-passphrase"
  if [ ! -f "$ENV_FILE" ]; then
    [ -f "$passfile" ] || (umask 077; random_string 48 > "$passfile")
    chown root:root "$passfile"; chmod 600 "$passfile"
    backup_lines="# Backups are encrypted with the passphrase in this file. Keep a copy of it somewhere safe.
BACKUP_PASSPHRASE_FILE=$passfile"
  fi
  [ ! -f "$ENV_FILE" ] || cp "$ENV_FILE" "$ENV_FILE.backup-$(date +%Y%m%d-%H%M%S)"
  local keep=""
  [ -f "$ENV_FILE" ] && keep="$(grep -Ev '^(#|$|DJANGO_SECRET_KEY=|DJANGO_DEBUG=|DJANGO_ALLOWED_HOSTS=|DJANGO_CSRF_TRUSTED_ORIGINS=|DJANGO_BEHIND_HTTPS_PROXY=|DJANGO_SSL_REDIRECT=|DATABASE_URL=|POSTGRES_PASSWORD=|TIME_ZONE=)' "$ENV_FILE" || true)"
  [ -n "$keep" ] || keep="SIS_ADAPTER=csv
SIS_CSV_DIR=$APP_DIR/data/schedule"
  umask 027
  cat > "$ENV_FILE" <<EOF
# Syllabrary settings, written by syllabrary-service.sh on $(date +%Y-%m-%d).
# Explained in docs/install/linux-docker.md, Appendix B. After a change:
#   sudo systemctl restart syllabrary
DJANGO_ALLOWED_HOSTS=$host,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://$host
DJANGO_BEHIND_HTTPS_PROXY=true
DJANGO_SECRET_KEY=$secret
DJANGO_DEBUG=false
DATABASE_URL=$url
$POSTGRES_PASSWORD_LINE
TIME_ZONE=$tz
$backup_lines

$keep
EOF
  umask 022
  if [ -n "$backup_lines" ]; then
    say ""
    say "Backups will be encrypted. The passphrase is in $passfile."
    say "IMPORTANT: copy it to a safe place now (a password manager or your IT department's"
    say "secrets vault). Without it, nobody can restore a backup. Show it with: sudo cat $passfile"
  fi

  install_python
  prepare_app
  write_units
  systemctl enable --now syllabrary >/dev/null
  systemctl restart syllabrary
  systemctl enable --now syllabrary-backup.timer >/dev/null
  systemctl enable --now syllabrary-health.timer >/dev/null
  # Only when this script's local PostgreSQL holds the data; a database run
  # elsewhere is restore-tested with its own team's tools.
  [ -z "$POSTGRES_PASSWORD_LINE" ] || systemctl enable --now syllabrary-verify.timer >/dev/null
  write_nginx "$host"

  if [ "$https" = automatic ]; then
    say "Getting a certificate from Let's Encrypt..."
    if certbot --nginx -d "$host" --non-interactive --agree-tos --register-unsafely-without-email --redirect; then
      say "HTTPS is on."
    else
      say "Couldn't get a certificate yet (see the Troubleshooting part of the guide)."
      say "The site works on http:// meanwhile. Try again later with: sudo certbot --nginx -d $host --redirect"
    fi
  fi

  sleep 2
  if curl -fsS -o /dev/null -H "Host: localhost" -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/healthz; then
    say ""
    say "Syllabrary is running. Open https://$host (or http://$host until HTTPS is on)."
    say "Next: create your administrator login with:  sudo syllabrary-manage createsuperuser"
  else
    journalctl -u syllabrary -n 30 --no-pager || true
    die "Syllabrary didn't answer. The log is above; see Troubleshooting in docs/install/linux-service.md."
  fi
}

# Backups: the database (when it is the local PostgreSQL this script set up),
# .env and the data folder, in one file under backups/ that only root can
# read. With BACKUP_PASSPHRASE_FILE in .env, the file is encrypted (AES-256).
cmd_backup() {
  need_root
  [ -f "$ENV_FILE" ] || die "Syllabrary isn't installed here yet."
  local keep pass work stamp file
  keep="$(env_get BACKUP_KEEP)"; case "$keep" in ''|*[!0-9]*) keep=14 ;; esac
  pass="$(env_get BACKUP_PASSPHRASE_FILE)"
  mkdir -p "$BACKUP_DIR"; chmod 700 "$BACKUP_DIR"
  stamp="$(date +%Y-%m-%d-%H%M%S)"; work="$(mktemp -d)"; file="$BACKUP_DIR/syllabrary-$stamp.tar.gz"
  umask 077
  if [ -n "$(env_get POSTGRES_PASSWORD)" ]; then
    (cd / && sudo -u postgres pg_dump --clean --if-exists --no-owner syllabrary) > "$work/database.sql" \
      || { rm -rf "$work"; die "The database backup failed."; }
  else
    printf 'The database is run elsewhere; back it up with its own tools.\n' > "$work/DATABASE-NOT-INCLUDED.txt"
  fi
  cp "$ENV_FILE" "$work/settings.env"
  tar -C "$APP_DIR" --exclude='data/import' -cf "$work/data.tar" data 2>/dev/null || true
  version_info > "$work/VERSION.txt"
  {
    printf 'Syllabrary backup made %s on %s\n' "$(date)" "$(hostname)"
    cat "$work/VERSION.txt"
    printf 'Restore with: sudo %s restore %s (add --with-files for the data folder and settings)\n' "$0" "$(basename "$file")"
  } > "$work/README.txt"
  tar -C "$work" -czf "$file" .
  rm -rf "$work"
  if [ -z "$pass" ]; then
    say "WARNING: this backup is NOT encrypted. It holds .env (secret key, database password),"
    say "the LMS signing key and faculty CVs. To encrypt backups, see docs/security.md (Backups)."
  fi
  if [ -n "$pass" ]; then
    [ -r "$pass" ] || { rm -f "$file"; die "Can't read BACKUP_PASSPHRASE_FILE ($pass)."; }
    openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -salt -pass "file:$pass" -in "$file" -out "$file.enc" \
      || { rm -f "$file" "$file.enc"; die "Encrypting the backup failed."; }
    rm -f "$file"; file="$file.enc"
  fi
  umask 022
  ls -1t "$BACKUP_DIR"/syllabrary-*.tar.gz* 2>/dev/null | tail -n +"$((keep + 1))" | while read -r old; do rm -f "$old"; done
  say "Backup saved: $file"
  LAST_BACKUP="$file"
  # Tell Syllabrary, for its Site check page and health alerts (never fails the backup).
  # Only when the database is in the backup; a database run elsewhere has its own backups.
  if [ -n "$(env_get POSTGRES_PASSWORD)" ] && [ -x "$MANAGE_BIN" ]; then
    "$MANAGE_BIN" record_backup --note "$(basename "$file")" >/dev/null 2>&1 || true
  fi
  if [ -n "$(env_get BACKUP_OFFSITE_DEST)" ]; then
    offsite_copy "$file" "$keep"
  else
    say "Copy backups to another place too (another server or storage), in case this server is lost."
    say "Set BACKUP_OFFSITE_DEST in .env and this command does it for you."
  fi
}

# offsite_copy FILE KEEP: copy a finished backup to BACKUP_OFFSITE_DEST. An existing
# folder (another disk, a mounted SMB/NFS share) is copied to directly; otherwise a
# value with a ":" is used as an rclone remote. A failed copy never fails the backup
# itself; it is recorded, and the Site check page and health alerts say so.
offsite_copy() {
  local file="$1" keep="$2" dest problem=""
  dest="$(env_get BACKUP_OFFSITE_DEST)"
  if [ -d "$dest" ]; then
    if ! cp "$file" "$dest/" 2>/dev/null; then
      problem="Couldn't write the backup to $dest. Is it full, or read-only?"
    else
      # Keep the same number of backups offsite as locally.
      ls -1t "$dest"/syllabrary-*.tar.gz* 2>/dev/null | tail -n +"$((keep + 1))" | while read -r old; do rm -f "$old"; done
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
    [ ! -x "$MANAGE_BIN" ] || "$MANAGE_BIN" record_backup --offsite --failed --note "$problem" >/dev/null 2>&1 || true
    return 0
  fi
  say "Offsite copy saved: $dest/$(basename "$file")"
  [ ! -x "$MANAGE_BIN" ] || "$MANAGE_BIN" record_backup --offsite --note "to $dest" >/dev/null 2>&1 || true
}

# Restore the newest backup (or the named one) into a throwaway PostgreSQL database
# and check what came out, proving the backups can actually be restored. The real
# database is never touched. A monthly timer runs this; the result shows on the
# Site check page, and health alerts email administrators when it fails.
cmd_verify_backup() {
  need_root
  [ -f "$ENV_FILE" ] || die "Syllabrary isn't installed here yet."
  [ -n "$(env_get POSTGRES_PASSWORD)" ] || die "Your database is run elsewhere, so its own team's tools restore it. Test a restore with those (and manage.py record_backup --verified afterwards, if you want the Site check page to know)."
  local file="${1:-}"
  if [ -z "$file" ]; then
    file="$(ls -1t "$BACKUP_DIR"/syllabrary-*.tar.gz* 2>/dev/null | head -n 1 || true)"
    [ -n "$file" ] || die "There are no backups in $BACKUP_DIR yet. Make one first: sudo $0 backup"
  fi
  [ -f "$file" ] || [ ! -f "$BACKUP_DIR/$file" ] || file="$BACKUP_DIR/$file"
  [ -f "$file" ] || die "Can't find $file"
  say "Restore test: putting $(basename "$file") into a scratch database. The real database is not touched."
  local work scratch="syllabrary_verify" problem="" detail="" tables=0 migrations=0
  work="$(mktemp -d)"
  if ! unpack_backup "$file" "$work"; then
    problem="the backup file couldn't be read or decrypted"
  else
    sudo -u postgres dropdb --if-exists "$scratch" >/dev/null 2>&1 || true
    if ! sudo -u postgres createdb "$scratch" >/dev/null 2>&1; then
      problem="the scratch database couldn't be created"
    elif ! sudo -u postgres psql -d "$scratch" -v ON_ERROR_STOP=1 -q < "$work/database.sql" >/dev/null 2>"$work/load-errors"; then
      problem="loading the backup into the scratch database failed: $(tail -n 1 "$work/load-errors" 2>/dev/null | cut -c1-200)"
    else
      tables="$(sudo -u postgres psql -d "$scratch" -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'" 2>/dev/null | tr -d '[:space:]')"
      migrations="$(sudo -u postgres psql -d "$scratch" -tAc "SELECT count(*) FROM django_migrations" 2>/dev/null | tr -d '[:space:]')"
      if [ "${tables:-0}" -lt 20 ] 2>/dev/null || [ "${migrations:-0}" -lt 1 ] 2>/dev/null; then
        problem="the restored database looks wrong (${tables:-0} tables, ${migrations:-0} database updates applied)"
      else
        detail="$(basename "$file"): $tables tables restored"
      fi
    fi
    sudo -u postgres dropdb --if-exists "$scratch" >/dev/null 2>&1 || true
  fi
  rm -rf "$work"
  if [ -n "$problem" ]; then
    say "FAILED: $problem"
    say "Until this is fixed, assume the backups cannot be restored. See docs/site-health.md."
    [ ! -x "$MANAGE_BIN" ] || "$MANAGE_BIN" record_backup --verified --failed --note "$problem" >/dev/null 2>&1 || true
    return 1
  fi
  say "OK: the backup restores cleanly ($detail)."
  [ ! -x "$MANAGE_BIN" ] || "$MANAGE_BIN" record_backup --verified --note "$detail" >/dev/null 2>&1 || true
}

# Set up single sign-on by answering a few questions. Writes the SSO_* settings,
# prints exactly what to register with the identity team, restarts and says how
# to test. Microsoft Entra ID gets its own shortcuts; any OpenID Connect
# provider works; SAML is pointed at the guide (it needs files, not answers).
cmd_sso() {
  need_root
  [ -f "$ENV_FILE" ] || die "Syllabrary isn't installed here yet."
  [ -t 0 ] || die "sso asks questions, so run it yourself in a terminal. To script it, set the SSO_* lines in .env (docs/single-sign-on.md)."
  local host protocol issuer client_id secret domains expires current
  host="$(env_get DJANGO_ALLOWED_HOSTS | cut -d, -f1)"
  [ -n "$host" ] && [ "$host" != "localhost" ] || host="syllabus.example.edu"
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
  systemctl restart syllabrary
  say ""
  say "Test it now, BEFORE telling anyone: open https://$host/ in a private browser"
  say "window and use the new sign-in button. If it fails, the fixes for every common"
  say "error are in docs/single-sign-on.md (Troubleshooting); your password sign-in"
  say "still works throughout."
  say "Once it works, consider limiting passwords to administrators only:"
  say "  set LOCAL_LOGIN=admins-only in .env, then sudo systemctl restart syllabrary"
}

# Collect what a helper needs to see into one file: versions, service state,
# recent logs, health results, the update ledger, and the settings WITH EVERY
# SECRET REMOVED. Logs can still name people (sign-ins, email addresses), so
# read the file before sending it anywhere.
cmd_support_bundle() {
  need_root
  local work out stamp
  stamp="$(date +%Y-%m-%d-%H%M)"
  work="$(mktemp -d)"
  out="$APP_DIR/support-bundle-$stamp.tar.gz"
  {
    printf 'Syllabrary support bundle, made %s on %s\n\n' "$(date)" "$(hostname)"
    version_info
    printf '\nuname: %s\n' "$(uname -a)"
    printf '\nDisk space:\n'; df -h "$APP_DIR" 2>/dev/null || true
    printf '\nMemory:\n'; free -h 2>/dev/null || true
  } > "$work/system.txt"
  systemctl status syllabrary syllabrary-backup.timer syllabrary-health.timer syllabrary-verify.timer syllabrary-sync.timer --no-pager > "$work/services.txt" 2>&1 || true
  journalctl -u syllabrary -n 400 --no-pager > "$work/log-app.txt" 2>&1 || true
  tail -n 200 /var/log/nginx/error.log > "$work/log-nginx.txt" 2>&1 || true
  if [ -f "$ENV_FILE" ]; then
    sed -E 's/^([A-Za-z0-9_]*(SECRET|PASSWORD|PASSPHRASE|TOKEN|KEY)[A-Za-z0-9_]*)=.+/\1=[hidden]/' "$ENV_FILE" > "$work/settings-redacted.env"
  fi
  [ ! -f "$UPDATE_STATE" ] || cp "$UPDATE_STATE" "$work/last-update.txt"
  ls -lt "$BACKUP_DIR"/syllabrary-*.tar.gz* > "$work/backups.txt" 2>&1 || true
  if [ -x "$MANAGE_BIN" ]; then
    "$MANAGE_BIN" check_health --no-email > "$work/health.txt" 2>&1 || true
    "$MANAGE_BIN" smoke_test > "$work/smoke-test.txt" 2>&1 || true
  fi
  (umask 077 && tar -C "$work" -czf "$out" .)
  rm -rf "$work"
  say "Support bundle saved: $out ($(du -h "$out" | cut -f1))"
  say ""
  say "It holds NO passwords or secrets (they are replaced with [hidden]), but the"
  say "logs can mention people's names and addresses. Open it and look before you"
  say "send it: tar -tzf $(basename "$out") lists the files inside."
  say "Attach it when you ask for help: https://github.com/mrothlis/syllabrary/issues"
}

# load_database WORKDIR: stop the service and replace the whole local database with
# WORKDIR/database.sql. The database is emptied first, so tables a newer version added
# don't linger when going back to an older backup.
load_database() {
  local work="$1"
  systemctl stop syllabrary
  chmod 755 "$work"; chmod 644 "$work/database.sql"
  (cd / && sudo -u postgres psql -d syllabrary -v ON_ERROR_STOP=1 -q -c 'SET client_min_messages = warning' \
    -c 'DROP SCHEMA public CASCADE' -c 'CREATE SCHEMA public AUTHORIZATION syllabrary') >/dev/null || return 1
  # The backup has no owners in it (pg_dump --no-owner), so restore AS the app's own
  # database login: the tables it creates then belong to that login, which can use them.
  # Restored as the postgres superuser, they would belong to postgres ("permission denied").
  (cd / && sudo -u postgres psql -d syllabrary -v ON_ERROR_STOP=1 -q -c 'SET ROLE syllabrary' -f "$work/database.sql") >/dev/null
}

# unpack_backup FILE WORKDIR: decrypt (if needed) and unpack a backup.
unpack_backup() {
  local file="$1" work="$2" pass
  pass="$(env_get BACKUP_PASSPHRASE_FILE)"
  if [ "${file%.enc}" != "$file" ]; then
    [ -n "$pass" ] && [ -r "$pass" ] || { say "This backup is encrypted and BACKUP_PASSPHRASE_FILE can't be read."; return 1; }
    openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -pass "file:$pass" -in "$file" -out "$work/b.tar.gz" || return 1
    tar -C "$work" -xzf "$work/b.tar.gz" || return 1
  else
    tar -C "$work" -xzf "$file" || return 1
  fi
  [ -s "$work/database.sql" ]
}

# What this copy of Syllabrary is: the release (or commit) and its newest database migration.
version_info() {
  local version migration
  version="$(git -C "$APP_DIR" describe --tags --always --dirty 2>/dev/null || echo unknown)"
  migration="$(find "$APP_DIR/syllabrary/migrations" -maxdepth 1 -name '0*.py' 2>/dev/null | sort | tail -n 1)"
  migration="$(basename "${migration:-unknown}" .py)"
  printf 'version=%s\nmigration=%s\n' "$version" "$migration"
}

# compare_versions FILE: warn when a backup was made by a different version than this one.
compare_versions() {
  local saved="$1" theirs ours their_mig our_mig
  if [ ! -f "$saved" ]; then
    say "Note: this backup doesn't say which Syllabrary version made it (it is older than this check)."
    return 0
  fi
  theirs="$(sed -n 's/^version=//p' "$saved")"; their_mig="$(sed -n 's/^migration=//p' "$saved")"
  ours="$(version_info | sed -n 's/^version=//p')"; our_mig="$(version_info | sed -n 's/^migration=//p')"
  [ "$their_mig" != "$our_mig" ] || [ "$theirs" != "$ours" ] || return 0
  say ""
  say "WARNING: this backup was made by Syllabrary $theirs (database $their_mig)."
  say "         This server now runs $ours (database $our_mig)."
  if [ "$their_mig" \> "$our_mig" ]; then
    say "         The backup is from a NEWER version. Switch this server to that version first:"
    say "           sudo $0 update --to ${theirs%%-*}"
    say "         then run this restore again. See \"Going back to an earlier version\" in docs/install/linux-service.md."
  else
    say "         The backup is from an older version. That is fine: the restore brings the"
    say "         database up to this version afterwards."
  fi
  say ""
}

cmd_restore() {
  need_root
  local file="" with_files=no arg pass work
  for arg in "$@"; do
    case "$arg" in
      --with-files) with_files=yes ;;
      -*) die "Unknown option: $arg" ;;
      *) file="$arg" ;;
    esac
  done
  [ -n "$file" ] || { ls -1t "$BACKUP_DIR"/syllabrary-*.tar.gz* 2>/dev/null || true; die "Say which one: sudo $0 restore backups/syllabrary-DATE.tar.gz"; }
  [ -f "$file" ] || [ ! -f "$BACKUP_DIR/$file" ] || file="$BACKUP_DIR/$file"
  [ -f "$file" ] || die "Can't find $file"
  pass="$(env_get BACKUP_PASSPHRASE_FILE)"; work="$(mktemp -d)"
  if [ "${file%.enc}" != "$file" ]; then
    [ -n "$pass" ] && [ -r "$pass" ] || { rm -rf "$work"; die "This backup is encrypted. Set BACKUP_PASSPHRASE_FILE in .env to the file with its passphrase."; }
    openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -pass "file:$pass" -in "$file" -out "$work/b.tar.gz" \
      || { rm -rf "$work"; die "Couldn't decrypt the backup: wrong passphrase?"; }
    tar -C "$work" -xzf "$work/b.tar.gz"
  else
    tar -C "$work" -xzf "$file" || { rm -rf "$work"; die "That file isn't a Syllabrary backup."; }
  fi
  [ -s "$work/database.sql" ] || { rm -rf "$work"; die "This backup has no database in it (the database is run elsewhere: restore it with its own tools)."; }
  compare_versions "$work/VERSION.txt"
  [ "$with_files" = no ] || say "This also puts back the files in the data folder from the backup."
  ask "This REPLACES everything in Syllabrary's database with the backup. Type yes to continue" ""
  [ "$REPLY" = yes ] || { rm -rf "$work"; die "Nothing was changed."; }
  say "Making a safety backup of the current data first..."; cmd_backup
  load_database "$work" \
    || { rm -rf "$work"; systemctl start syllabrary; die "Restoring failed. Your safety backup is the newest file in $BACKUP_DIR."; }
  say "Database restored."
  if [ "$with_files" = yes ]; then
    if [ -f "$work/data.tar" ]; then
      if tar -C "$APP_DIR" -xf "$work/data.tar"; then
        chown -R "$SVC_USER:$SVC_USER" "$APP_DIR/data"
        say "Data folder restored (files in the backup replaced the ones with the same name)."
      else
        say "WARNING: putting back the data folder failed. The database is restored."
      fi
    fi
    if [ -f "$work/settings.env" ]; then
      install -m 600 "$work/settings.env" "$APP_DIR/.env.from-backup"
      say "The settings saved in the backup are in $APP_DIR/.env.from-backup. Your .env was NOT changed."
      say "Compare them with:  sudo diff $APP_DIR/.env $APP_DIR/.env.from-backup"
      say "Copy over any line you need, then run: sudo systemctl restart syllabrary"
    fi
  fi
  rm -rf "$work"
  manage migrate --noinput  # a backup from an older version: bring its database up to this version
  systemctl start syllabrary
  say "Syllabrary restarted."
}

# The newest release tag (v1.2.3), or nothing when there are no releases yet.
# versionsort.suffix puts v1.0.0-alpha before v1.0.0.
newest_release() { git -C "$APP_DIR" -c versionsort.suffix=- tag -l 'v*' --sort=-v:refname | head -n 1; }
UPDATE_STATE="$BACKUP_DIR/last-update.txt"

# The site answers and passes the smoke test (pages, database updates, security headers).
verify_app() {
  local ok=no try
  for _ in $(seq 1 60); do
    curl -fsS -o /dev/null http://127.0.0.1:8000/healthz 2>/dev/null && { ok=yes; break; }
    sleep 2
  done
  [ "$ok" = yes ] || { say "Syllabrary doesn't answer (its web server or database isn't up)."; return 1; }
  manage help smoke_test >/dev/null 2>&1 || return 0  # an older version without the smoke test
  for try in 1 2 3; do
    manage smoke_test && return 0
    [ "$try" = 3 ] || { say "Trying again in 10 seconds..."; sleep 10; }
  done
  return 1
}

# Switch the code to this checkout's version and start it: packages, database updates, restart.
apply_version() {
  install_python && prepare_app && write_units || return 1
  systemctl enable --now syllabrary-health.timer >/dev/null 2>&1 || true
  [ -z "$(env_get POSTGRES_PASSWORD)" ] || systemctl enable --now syllabrary-verify.timer >/dev/null 2>&1 || true
  systemctl restart syllabrary
}

# rollback_to GIT_REF [BACKUP_FILE]: put back that version, and that database if given.
rollback_to() {
  local ref="$1" backup="${2:-}" work
  git -C "$APP_DIR" -c advice.detachedHead=false checkout -q "$ref" || { say "Couldn't switch the code back."; return 1; }
  if [ -n "$backup" ]; then
    work="$(mktemp -d)"
    unpack_backup "$backup" "$work" || { rm -rf "$work"; say "Couldn't read $backup."; return 1; }
    load_database "$work" || { rm -rf "$work"; say "Putting the database back failed."; return 1; }
    rm -rf "$work"
    say "Database put back from $(basename "$backup")."
  fi
  ( apply_version ) && verify_app
}

cmd_smoke_test() { need_root; manage smoke_test "$@"; }

cmd_rollback() {
  need_root
  [ -f "$UPDATE_STATE" ] || die "There is no update to undo on this server (no $UPDATE_STATE)."
  local before before_ref backup started result
  before="$(sed -n 's/^before=//p' "$UPDATE_STATE")"; before_ref="$(sed -n 's/^before_ref=//p' "$UPDATE_STATE")"
  backup="$(sed -n 's/^backup=//p' "$UPDATE_STATE")"; started="$(sed -n 's/^started=//p' "$UPDATE_STATE")"
  result="$(sed -n 's/^result=//p' "$UPDATE_STATE" | tail -n 1)"
  [ "$result" != "rolled-back" ] || die "The last update was already rolled back. Nothing to undo."
  say "This undoes the update made $started: the code goes back to $before."
  if [ -n "$backup" ]; then
    [ -f "$backup" ] || die "The backup made before the last update is gone ($backup). See \"Going back to an earlier version\" in docs/install/linux-service.md."
    say "The database goes back to the backup made just before the update ($(basename "$backup"))."
    say "Anything changed on the site since then is LOST from the site, but a safety backup is made first."
  else
    say "Your database is run elsewhere: restore its backup from before $started yourself, if the update changed it."
  fi
  ask "Type yes to continue" ""; [ "$REPLY" = yes ] || die "Nothing was changed."
  [ -z "$backup" ] || cmd_backup
  if rollback_to "$before_ref" "$backup"; then
    printf 'result=rolled-back\nrolled_back=%s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" >> "$UPDATE_STATE"
    say "Rolled back: Syllabrary is on $before again, and every check passed."
    return 0
  fi
  die "The rollback didn't finish. See \"Going back to an earlier version\" in docs/install/linux-service.md."
}

cmd_update() {
  need_root
  [ -f "$ENV_FILE" ] || die "Syllabrary isn't installed here yet. Run: sudo $0 install"
  local to="" target before after
  while [ $# -gt 0 ]; do
    case "$1" in
      --to) to="${2:-}"; [ -n "$to" ] || die "Say which version: --to v1.2.3"; shift 2 ;;
      --to=*) to="${1#--to=}"; shift ;;
      *) die "Unknown option: $1 (try: sudo $0 update --to v1.2.3)" ;;
    esac
  done
  cd "$APP_DIR"
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    git status --short --untracked-files=no
    die "Files that came with Syllabrary were changed on this server (listed above). Undo them with: cd $APP_DIR && sudo git checkout -- . and run update again."
  fi
  say "Checking for new versions..."
  git fetch --tags --quiet origin || die "Download failed. Check this server's internet access and try again."
  if [ -n "$to" ]; then
    git rev-parse -q --verify "refs/tags/$to" >/dev/null || { say "Released versions:"; git -c versionsort.suffix=- tag -l 'v*' --sort=-v:refname | head -n 10; die "There is no version called $to."; }
    target="$to"
  else
    target="$(newest_release)"
    if [ -z "$target" ]; then
      say "Note: no released versions yet, so this follows the newest code on the main branch,"
      say "which may include changes still being tested."
      target="origin/main"
    fi
  fi
  before="$(git describe --tags --always 2>/dev/null)"
  if [ "$(git rev-parse HEAD)" = "$(git rev-parse "$target^{commit}")" ]; then
    say "You already have $target ($before). Nothing to download."
    return 0
  fi
  if git merge-base --is-ancestor "$target" HEAD 2>/dev/null; then
    say "WARNING: $target is OLDER than the version you have ($before). Going back can leave the"
    say "database ahead of the code. To undo an update, restore the backup made before it instead"
    say "(see \"Going back to an earlier version\" in docs/install/linux-service.md)."
    [ -t 0 ] || die "Going back to an older version needs you to confirm it: run this command yourself."
    ask "Type yes to switch anyway" ""; [ "$REPLY" = yes ] || die "Nothing was changed."
  fi
  local before_ref backup=""
  before_ref="$(git rev-parse HEAD)"
  if [ -n "$(env_get POSTGRES_PASSWORD)" ]; then
    LAST_BACKUP=""; cmd_backup; backup="$LAST_BACKUP"
    [ -n "$backup" ] || die "The backup didn't finish, so nothing was updated."
  else
    say "Your database is run elsewhere: make sure it has a recent backup before going on."
    say "If this update fails, the code is rolled back automatically but the database is not."
  fi
  printf 'before=%s\nbefore_ref=%s\nbackup=%s\ntarget=%s\nstarted=%s\n' \
    "$before" "$before_ref" "$backup" "$target" "$(date '+%Y-%m-%d %H:%M:%S %Z')" > "$UPDATE_STATE"
  if [ "$target" = "origin/main" ]; then
    if ! { git checkout -q main 2>/dev/null || git checkout -q -b main origin/main; }; then
      die "Couldn't switch to the main branch. Nothing was changed."
    fi
    git merge -q --ff-only origin/main || die "Download failed. Nothing was changed."
  else
    git -c advice.detachedHead=false checkout -q "$target" || die "Couldn't switch to $target. Nothing was changed."
  fi
  after="$(git describe --tags --always 2>/dev/null)"
  say "Switched from $before to $after. What changed (from CHANGELOG.md):"
  git diff "$before_ref" HEAD -- CHANGELOG.md 2>/dev/null | sed -n 's/^+\([^+]\)/  \1/p' | head -n 40 || true
  # In a subshell, so a failed step (a package that won't install, a database update
  # that fails) comes back here for the rollback instead of stopping the script.
  if ( apply_version ) && verify_app; then
    printf 'finished=%s\nresult=ok\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" >> "$UPDATE_STATE"
    say "Updated from $before to $after, and every check passed."
    say "If you find a problem later, undo it with: sudo $0 rollback"
    return 0
  fi
  say ""
  say "The new version ($after) did not pass its checks. The last log lines:"
  journalctl -u syllabrary -n 30 --no-pager 2>/dev/null || true
  say "Rolling back automatically to $before..."
  printf 'finished=%s\nresult=rolled-back\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" >> "$UPDATE_STATE"
  if rollback_to "$before_ref" "$backup"; then
    die "The update to $after failed, and Syllabrary is back on $before$([ -n "$backup" ] && printf ' with its data as it was'). Please report what the log shows (SUPPORT.md)."
  fi
  die "The update failed AND the automatic rollback didn't finish. Follow \"Going back to an earlier version\" in docs/install/linux-service.md."
}

cmd_status() {
  systemctl --no-pager status syllabrary nginx | sed -n '1,12p'
  curl -fsS -H "Host: localhost" http://127.0.0.1:8000/healthz && say "  <- Syllabrary answers"
}

cmd_uninstall() {
  need_root
  ask "This removes the Syllabrary service and web server settings. Type DELETE to continue" ""
  [ "$REPLY" = DELETE ] || die "Nothing was changed."
  systemctl disable --now syllabrary syllabrary-sync.timer syllabrary-backup.timer syllabrary-health.timer 2>/dev/null || true
  rm -f "$UNIT" "$SYNC_UNIT" "$SYNC_TIMER" "$BACKUP_UNIT" "$BACKUP_TIMER" "$HEALTH_UNIT" "$HEALTH_TIMER" "$VERIFY_UNIT" "$VERIFY_TIMER" "$MANAGE_BIN" /etc/nginx/sites-enabled/syllabrary "$NGINX_SITE"
  systemctl daemon-reload; systemctl reload nginx 2>/dev/null || true
  say "Removed the service. Still on this server, for you to keep or delete:"
  say "  the folder $APP_DIR (with .env and backups)"
  say "  a local PostgreSQL database, if you chose one: sudo -u postgres dropdb syllabrary"
}

CMD="${1:-help}"
case "$CMD" in
  install) cmd_install ;;
  update) shift; cmd_update "$@" ;;
  rollback) cmd_rollback ;;
  smoke-test) shift; cmd_smoke_test "$@" ;;
  status) cmd_status ;;
  backup) cmd_backup ;;
  verify-backup) shift; cmd_verify_backup "$@" ;;
  restore) shift; cmd_restore "$@" ;;
  sso) cmd_sso ;;
  support-bundle) cmd_support_bundle ;;
  uninstall) cmd_uninstall ;;
  *) say "Usage: sudo $0 install | update [--to vX.Y.Z] | rollback | smoke-test | status | backup | verify-backup [FILE] | restore FILE [--with-files] | sso | support-bundle | uninstall"; [ "$CMD" = help ] ;;
esac; exit "$?"  # on the same line, so an update that replaces this file can't run stray lines
