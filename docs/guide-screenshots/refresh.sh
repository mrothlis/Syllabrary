#!/bin/sh
# Rebuild the screenshots used in docs/feature-guide.md from a fictional institution.
# Needs: the dev requirements (pip install -r requirements-dev.txt), Node and
# Playwright (npm install playwright && npx playwright install chromium).
# Run from anywhere:  sh docs/guide-screenshots/refresh.sh
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
WORK=$(mktemp -d)
PORT=${PORT:-8765}
export DJANGO_DEBUG=true DATABASE_URL="sqlite:///$WORK/db.sqlite3"
export DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,testserver SIS_SYNC_TIME=02:15
# Email "works" (printed to the server log) and the certificate check is off, for the Site check picture.
export EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend DEFAULT_FROM_EMAIL=syllabus-noreply@example.edu
export ALERT_EMAILS=webadmin@example.edu CERT_WARN_DAYS=0 TIME_ZONE=America/New_York
# Two-factor sign-in stays optional here, so the pictures show pages rather than the code prompt;
# capture.mjs still takes a picture of the setup page.
export TWO_FACTOR_REQUIRED=off
# The fictional institution connects live: the schedule, the instructor directory and the department
# table are read-only views in a made-up SIS reporting database (an SQLite file seed.py writes in
# $WORK). The address is relative, so pages show its short name; everything runs from $WORK.
CAMPUS_DB="sqlite:///campus_sis"
export SIS_ADAPTER=sql SIS_DATABASE_URL="$CAMPUS_DB"
export INSTRUCTOR_DIRECTORY_SOURCE=sql INSTRUCTOR_DIRECTORY_DATABASE_URL="$CAMPUS_DB"
export DEPARTMENT_SOURCE=sql DEPARTMENT_SOURCE_DATABASE_URL="$CAMPUS_DB"
cd "$WORK"

python "$HERE/seed.py" "$WORK"
python "$ROOT/manage.py" runserver "127.0.0.1:$PORT" --noreload >"$WORK/server.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; rm -rf "$WORK"' EXIT
sleep 3
node "$HERE/capture.mjs" "$WORK/manifest.json" "$ROOT/docs/screenshots/guide" "http://localhost:$PORT"
