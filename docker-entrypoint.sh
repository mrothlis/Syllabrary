#!/bin/sh
set -e
# Apply database migrations on start; safe to repeat. With several copies of
# the app starting together (a cluster or autoscaling), set RUN_MIGRATIONS=false
# and run "python manage.py migrate" once as a release step instead.
if [ "${RUN_MIGRATIONS:-true}" != "false" ]; then
  python manage.py migrate --noinput
  # First admin from DJANGO_SUPERUSER_* settings and the starter template, if missing.
  python manage.py setup_site
fi
exec "$@"
