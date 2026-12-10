#!/bin/bash
# Run the Docker image the way the cloud platforms in docs/install/ run it,
# against a real PostgreSQL, and check each one works:
#   Google Cloud Run      PORT=8080 set by the platform
#   Azure Container Apps  target port 8000
#   AWS ECS Express Mode  port 8000, WEB_CONCURRENCY=2
#   read-only filesystem  (a common hardening setting)
#   a random non-root UID (OpenShift and some Kubernetes platforms)
# Each one: HTTPS proxy in front, settings only from the environment, the
# first administrator from DJANGO_SUPERUSER_*, and the platform health probe
# on /healthz by IP address over plain http.
#
# Usage: tests/container/smoke.sh IMAGE      (for example syllabrary:ci)
# Needs docker and curl. Uses host port 9000 and the container names
# syllabrary-smoke-db and syllabrary-smoke-app.
set -u
IMG=${1:?usage: $0 IMAGE}
NET=syllabrary-smoke
DB=syllabrary-smoke-db
APP=syllabrary-smoke-app
BASE=http://127.0.0.1:9000
SITE=syllabus.example.app
ADMIN_PW=Smoke-Admin-pass-0123
TMP=$(mktemp -d)
failed=0

cleanup() { docker rm -f "$APP" "$DB" >/dev/null 2>&1; docker network rm "$NET" >/dev/null 2>&1; }
trap 'cleanup; rm -rf "$TMP"' EXIT
cleanup
docker network create "$NET" >/dev/null
docker run -d --name "$DB" --network "$NET" -e POSTGRES_USER=syllabrary -e POSTGRES_PASSWORD=smoke \
  -e POSTGRES_DB=syllabrary postgres:17 >/dev/null || exit 1
for _ in $(seq 60); do docker exec "$DB" pg_isready -U syllabrary -d syllabrary >/dev/null 2>&1 && break; sleep 1; done
sleep 2

check() { # description, then a command that succeeds when the check passes
  local what=$1; shift
  if "$@"; then echo "  OK   $what"; else echo "  FAIL $what"; scenario_failed=1; fi
}
code_is() { [ "$(curl -s -o /dev/null -w '%{http_code}' "${@:2}")" = "$1" ]; }

scenario() { # name, container port, extra docker run arguments...
  local name=$1 port=$2; shift 2
  scenario_failed=0
  docker rm -f "$APP" >/dev/null 2>&1
  docker exec "$DB" psql -U syllabrary -q -c "set client_min_messages=warning" \
    -c "drop schema public cascade" -c "create schema public" >/dev/null
  echo "== $name"
  docker run -d --name "$APP" --network "$NET" -p "127.0.0.1:9000:$port" \
    --cap-drop ALL --security-opt no-new-privileges:true \
    -e DATABASE_URL="postgres://syllabrary:smoke@$DB:5432/syllabrary" \
    -e DJANGO_SECRET_KEY=smoke-test-only-secret-key-long-enough-0123456789abcdef \
    -e DJANGO_SUPERUSER_USERNAME=admin -e DJANGO_SUPERUSER_PASSWORD="$ADMIN_PW" \
    -e DJANGO_BEHIND_HTTPS_PROXY=true -e DJANGO_SSL_REDIRECT=true -e TIME_ZONE=America/New_York \
    -e DJANGO_ALLOWED_HOSTS="$SITE" -e DJANGO_CSRF_TRUSTED_ORIGINS="https://$SITE" \
    "$@" "$IMG" >/dev/null

  local up=1
  for _ in $(seq 60); do code_is 200 "$BASE/healthz" && up=0 && break; sleep 1; done
  check "platform health probe: /healthz by IP over plain http" test $up = 0
  local H=(-H "Host: $SITE" -H "X-Forwarded-Proto: https")
  check "home page through the HTTPS proxy" code_is 200 "${H[@]}" "$BASE/"
  check "plain http is sent to https" \
    test "$(curl -s -o /dev/null -w '%{redirect_url}' -H "Host: $SITE" "$BASE/")" = "https://$SITE/"
  local css
  css=$(curl -s "${H[@]}" "$BASE/" | grep -o '/static/[^"]*\.css' | head -1)
  check "stylesheet served ($css)" code_is 200 "${H[@]}" "$BASE$css"
  check "unknown web address refused" code_is 400 -H "Host: other.example.com" -H "X-Forwarded-Proto: https" "$BASE/"

  # Sign in as the administrator made from DJANGO_SUPERUSER_*. The CSRF cookie
  # is Secure (HTTPS only), so it is handed back by hand on this http link.
  local ck tok signin
  ck=$(curl -s -D - -o "$TMP/login.html" "${H[@]}" "$BASE/accounts/login/" | sed -n 's/^Set-Cookie: csrftoken=\([^;]*\).*/\1/Ip')
  tok=$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*' "$TMP/login.html" | head -1 | sed 's/.*value="//')
  signin=$(curl -s -o /dev/null -w '%{http_code}' "${H[@]}" -H "Cookie: csrftoken=$ck" \
    -H "Referer: https://$SITE/accounts/login/" --data-urlencode "csrfmiddlewaretoken=$tok" \
    --data-urlencode username=admin --data-urlencode "password=$ADMIN_PW" "$BASE/accounts/login/")
  check "administrator from DJANGO_SUPERUSER_* can sign in (HTTP $signin)" test "$signin" = 302
  check "not running as root" test "$(docker exec "$APP" id -u)" != 0
  check "no errors from the web server in the log" \
    sh -c "! docker logs '$APP' 2>&1 | grep -E '^\[[0-9: +-]+\] \[[0-9]+\] \[(ERROR|CRITICAL)\]'"

  if [ $scenario_failed = 1 ]; then
    failed=1
    echo "  --- container log (last 30 lines) ---"
    docker logs "$APP" 2>&1 | tail -30 | sed 's/^/  /'
  fi
}

scenario "Google Cloud Run (PORT=8080)" 8080 -e PORT=8080 -e K_SERVICE=syllabrary
scenario "Azure Container Apps (target port 8000)" 8000
scenario "AWS ECS Express Mode (port 8000, WEB_CONCURRENCY=2)" 8000 -e WEB_CONCURRENCY=2
scenario "Read-only filesystem (writable /tmp only)" 8000 --read-only --tmpfs /tmp
scenario "Random non-root user ID (OpenShift style)" 8000 --user 1000770000:0

[ $failed = 0 ] && echo "All container checks passed." || echo "Some container checks FAILED."
exit $failed
