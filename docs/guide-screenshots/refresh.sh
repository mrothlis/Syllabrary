#!/bin/sh
# Rebuild the screenshots used in docs/feature-guide.md from a fictional campus.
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
# A made-up instructor directory; seed.py --sync-runs writes the file and reads it once.
export INSTRUCTOR_DIRECTORY_SOURCE=csv INSTRUCTOR_DIRECTORY_LOCATION="$WORK/instructor_directory.csv"
# A made-up official department table; seed.py --sync-runs writes the file and reads it once.
export DEPARTMENT_SOURCE=csv DEPARTMENT_SOURCE_LOCATION="$WORK/departments.csv"

python "$HERE/seed.py" "$WORK"
python "$ROOT/manage.py" runserver "127.0.0.1:$PORT" --noreload >"$WORK/server.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; rm -rf "$WORK"' EXIT
sleep 3
node "$HERE/capture.mjs" "$WORK/manifest.json" "$ROOT/docs/screenshots/guide" "http://localhost:$PORT"
