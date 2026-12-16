# Python 3.12 on Debian 13 "trixie", slim (no compilers or extra tools).
# Dependabot proposes base-image updates; rebuild monthly for OS security fixes.
FROM python:3.12-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
RUN useradd --create-home --uid 1000 app

# Extra database drivers, if you don't use PostgreSQL: "sqlserver", "mysql" or both.
# "oracle" adds the driver for an instructor directory in an Oracle database (Banner).
ARG DATABASE_DRIVERS=""
COPY requirements*.txt ./
# Exact versions with checksums (requirements-lock.txt), so every build gets
# the same, verified packages. See CONTRIBUTING.md to update them.
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && pip install --require-hashes -r requirements-lock.txt \
    && for d in $DATABASE_DRIVERS; do case "$d" in \
         sqlserver) apt-get update && apt-get install -y --no-install-recommends unixodbc \
                    && pip install -r requirements-sqlserver.txt ;; \
         mysql) apt-get update && apt-get install -y --no-install-recommends default-libmysqlclient-dev build-essential pkg-config \
                && pip install -r requirements-mysql.txt \
                && apt-get purge -y build-essential pkg-config && apt-get autoremove -y ;; \
         oracle) pip install -r requirements-oracle.txt ;; \
         *) echo "Unknown database driver: $d" >&2; exit 1 ;; \
       esac; done \
    && rm -rf /var/lib/apt/lists/*

# Code is owned by root and read-only to the app user, so a compromised app
# process cannot change it.
COPY . .
RUN DJANGO_SECRET_KEY=build-only-placeholder-not-used-at-runtime-0000 python manage.py collectstatic --noinput \
    && chmod +x docker-entrypoint.sh

# Release images record the commit and date they were built from (shown on the
# Site check page and by manage.py smoke_test). See docs/releases.md.
ARG SYLLABRARY_BUILD=""
ENV SYLLABRARY_BUILD=${SYLLABRARY_BUILD}

USER app
EXPOSE 8000
# Docker marks the container unhealthy if the site or its database stops answering.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT', '8000'), timeout=4)" || exit 1
ENTRYPOINT ["./docker-entrypoint.sh"]
# PORT is set by some cloud platforms (Google Cloud Run, Azure App Service); 8000 otherwise.
CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-3} --no-control-socket --access-logfile -"]
