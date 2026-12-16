"""Django settings for Syllabrary.

Every deployment-specific value comes from an environment variable so the same
container image runs at any institution. Institution branding and templates are
set in the admin, not here.
"""

import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    """Read NAME=value lines from a settings file into the environment.

    Installs without Docker (a Linux service, Windows and IIS) keep their
    settings in a .env file next to manage.py, like the Docker install does.
    Values already set in the environment win, and Docker never copies .env
    into the image, so containers are unaffected.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(name, value)


load_env_file(Path(os.environ.get("SYLLABRARY_ENV_FILE", BASE_DIR / ".env")))


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
# Which copy this is: production (the real site), test or development. Anything
# but production shows a "test site" banner on every page, asks search engines
# not to list it, and marks every email it sends. See docs/operations.md.
SYLLABRARY_ENVIRONMENT = os.environ.get("SYLLABRARY_ENVIRONMENT", "production").strip().lower() or "production"
if SYLLABRARY_ENVIRONMENT not in ("production", "test", "development"):
    raise RuntimeError("SYLLABRARY_ENVIRONMENT must be production, test or development.")
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "insecure-dev-key-do-not-use-in-production"
    else:
        raise RuntimeError("Set DJANGO_SECRET_KEY (or DJANGO_DEBUG=true for local development).")
# The key signs sessions and LMS launch pages, so a known or short one lets
# anyone sign in as anyone. Refuse the example value from .env.example.
if not DEBUG and (len(SECRET_KEY) < 32 or SECRET_KEY.startswith("change-me")):
    raise RuntimeError(
        "DJANGO_SECRET_KEY is the example value or too short. Generate one with: "
        'python -c "import secrets; print(secrets.token_urlsafe(50))"'
    )

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "syllabrary",
    "integrations",
    # Single sign-on (see config/sso.py and docs/single-sign-on.md).
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.openid_connect",
]

MIDDLEWARE = [
    # Answers /healthz before the host check, for load balancers and cloud
    # platforms that probe the container by IP address.
    "syllabrary.health.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Content Security Policy and Permissions Policy (see syllabrary/security_headers.py).
    "syllabrary.security_headers.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Lets the audit trail name who made a change (syllabrary/audit.py).
    "syllabrary.audit.AuditContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # After a password sign-in, asks for the code from an authenticator app
    # (TWO_FACTOR_REQUIRED, syllabrary/two_factor.py).
    "syllabrary.two_factor.TwoFactorMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # A mounted theme folder (THEME_DIR) overrides any built-in template.
        "DIRS": [p for p in [os.environ.get("THEME_DIR"), BASE_DIR / "templates"] if p],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "syllabrary.context_processors.site_settings",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
    )
}
# SQL Server: DATABASE_URL=mssql://user:password@host:1433/database uses
# Microsoft's mssql-django backend (pip install -r requirements-sqlserver.txt)
# with its bundled mssql-python driver, so no separate ODBC driver install.
if os.environ.get("DATABASE_URL", "").lower().startswith(("mssql://", "mssqlms://")):
    DATABASES["default"]["ENGINE"] = "mssql"
    DATABASES["default"].setdefault("OPTIONS", {}).setdefault("python_driver", "mssql_python")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
if DEBUG:
    STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "syllabrary:my_syllabi"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
LOGOUT_REDIRECT_URL = "syllabrary:browse"

# Behind a TLS-terminating reverse proxy
DJANGO_BEHIND_HTTPS_PROXY = env_bool("DJANGO_BEHIND_HTTPS_PROXY", False)
if DJANGO_BEHIND_HTTPS_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Optional hardening once the whole site is served over HTTPS. HSTS makes
# browsers refuse plain HTTP for this many seconds: start small (3600), then
# raise it to a year (31536000) once everything works.
SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT", False)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "0"))
# Only when every site under this hostname is HTTPS-only (ask IT staff).
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", False)
# Cookies only over HTTPS whenever the site is served over HTTPS.
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = DJANGO_BEHIND_HTTPS_PROXY or SECURE_SSL_REDIRECT

# Signed-in sessions end after this many hours without activity (default 24),
# and when the browser is closed if DJANGO_SESSION_BROWSER_CLOSE=true. Each
# page visit restarts the clock. WCAG 2.2.1 treats a limit under 20 hours as
# a time limit that must warn people, so shorter values trade accessibility
# for security; faculty may lose typing if a session ends mid-edit.
SESSION_COOKIE_AGE = int(float(os.environ.get("DJANGO_SESSION_HOURS", "24")) * 3600)
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = env_bool("DJANGO_SESSION_BROWSER_CLOSE", False)
SESSION_COOKIE_HTTPONLY = True
# One-time messages (some carry new temporary passwords) stay on the server,
# not in a browser cookie.
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

# Content Security Policy (syllabrary/security_headers.py). Leave CSP_POLICY
# empty for the built-in policy; CSP_REPORT_ONLY=true only reports problems.
CSP_POLICY = os.environ.get("CSP_POLICY", "").strip()
CSP_REPORT_ONLY = env_bool("CSP_REPORT_ONLY", False)

# Uploads: faculty CV PDFs have their own size limit (set in the admin). This
# caps every other request body, so nobody can send a huge form.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# --- Logging ------------------------------------------------------------------
# Everything goes to standard output, where Docker, systemd, IIS and cloud
# platforms collect it. LOG_FORMAT=json writes one JSON object per line for a
# log system (SIEM). LOG_FILE also writes to a file that rotates at 10 MB
# (keeping 10), mainly for Windows installs. The audit trail (sign-ins,
# publishing, admin changes) uses the "syllabrary.audit" logger: see
# syllabrary/audit.py and docs/security.md.
# Audit events are also kept in the database (Admin, Audit events) for this
# many days; manage.py prune_audit_log, run nightly, removes older ones.
# 0 keeps them all. Your records retention schedule decides the right value.
AUDIT_RETENTION_DAYS = int(os.environ.get("AUDIT_RETENTION_DAYS", "0"))

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_FORMAT = os.environ.get("LOG_FORMAT", "text").strip().lower()
LOG_FILE = os.environ.get("LOG_FILE", "").strip()
_log_handlers = ["console"] + (["file"] if LOG_FILE else [])
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "text": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
        "json": {"()": "syllabrary.log_format.JSONFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json" if LOG_FORMAT == "json" else "text",
        },
        **(
            {
                "file": {
                    "class": "logging.handlers.RotatingFileHandler",
                    "filename": LOG_FILE,
                    "maxBytes": 10 * 1024 * 1024,
                    "backupCount": 10,
                    "encoding": "utf-8",
                    "formatter": "json" if LOG_FORMAT == "json" else "text",
                }
            }
            if LOG_FILE
            else {}
        ),
    },
    "root": {"handlers": _log_handlers, "level": LOG_LEVEL},
    "loggers": {
        # Django's own request logging is noisy at INFO; errors and security warnings still show.
        "django": {"level": "WARNING"},
        "syllabrary.audit": {"level": "INFO"},
    },
}

# Sign-in throttling (syllabrary/login_throttle.py). Failed password sign-ins
# are counted in the database, so all workers and restarts share the counts.
# After LOGIN_MAX_FAILURES failures for one username, or
# LOGIN_MAX_FAILURES_PER_IP from one network address, sign-in pauses: 1 minute
# at first, doubling each time up to LOGIN_LOCKOUT_MINUTES. 0 turns a limit off.
# Two-factor sign-in (a code from an authenticator app) after a username-and-password
# sign-in: "admins" (staff and superusers; the default), "everyone", or "off" (anyone
# may still turn it on for their own account). Single sign-on and LMS launches are
# not asked: require MFA in the identity provider. See docs/security.md.
TWO_FACTOR_REQUIRED = os.environ.get("TWO_FACTOR_REQUIRED", "admins").strip().lower() or "admins"
if TWO_FACTOR_REQUIRED not in ("admins", "everyone", "off"):
    raise RuntimeError("TWO_FACTOR_REQUIRED must be admins, everyone or off.")

LOGIN_MAX_FAILURES = int(os.environ.get("LOGIN_MAX_FAILURES", "10"))
LOGIN_MAX_FAILURES_PER_IP = int(os.environ.get("LOGIN_MAX_FAILURES_PER_IP", "50"))
LOGIN_LOCKOUT_MINUTES = int(os.environ.get("LOGIN_LOCKOUT_MINUTES", "15"))
# How many reverse proxies (Caddy, IIS, a load balancer) stand in front of the
# app and add to X-Forwarded-For. Used, with DJANGO_BEHIND_HTTPS_PROXY=true, to
# find the visitor's real address for the audit trail and sign-in throttling.
# The bundled Caddy is 1; Caddy behind a cloud load balancer is 2.
TRUSTED_PROXY_COUNT = int(os.environ.get("TRUSTED_PROXY_COUNT", "1"))

# --- Email and health alerts ------------------------------------------------
# Outgoing email goes through your institution's mail relay (SMTP). Ask IT for the
# relay's name and port, a sender address, and to allow this server to send
# through it. Leave EMAIL_HOST empty and Syllabrary sends no email: health
# problems still show on the Site check page and in the log.
# See docs/site-health.md.
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
# STARTTLS (usually port 587) or implicit TLS (usually port 465); never both.
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", False)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "20"))
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "").strip() or "syllabrary@localhost"
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_SUBJECT_PREFIX = (
    "[Syllabrary] " if SYLLABRARY_ENVIRONMENT == "production" else f"[Syllabrary {SYLLABRARY_ENVIRONMENT.upper()}] "
)
# Who gets health alerts, comma-separated. Empty: every active superuser with an email address.
ALERT_EMAILS = env_list("ALERT_EMAILS")
# false: check_health still checks and records problems, but emails nobody.
HEALTH_ALERTS_ENABLED = env_bool("HEALTH_ALERTS_ENABLED", True)
# An alert that is still a problem is sent again after this many hours.
ALERT_REPEAT_HOURS = int(os.environ.get("ALERT_REPEAT_HOURS", "24"))
# The site's public address, such as https://syllabus.example.edu, for links in
# emails and the certificate check. Empty: the first name in DJANGO_ALLOWED_HOSTS.
SITE_URL = os.environ.get("SYLLABRARY_SITE_URL", "").strip().rstrip("/")
# Warn when the newest backup Syllabrary heard about (manage.py record_backup,
# which the bundled backup commands run) is older than this. 0: don't check,
# for example when your database platform does the backups.
BACKUP_MAX_AGE_HOURS = int(os.environ.get("BACKUP_MAX_AGE_HOURS", "26"))
# Where syllabrary.sh backup copies each backup after saving it locally: a
# mounted folder (another disk, an SMB/NFS share) or an rclone remote such as
# "offsite:syllabrary-backups". Empty: backups stay on this server only, and
# the Site check page reminds you to copy them elsewhere.
BACKUP_OFFSITE_DEST = os.environ.get("BACKUP_OFFSITE_DEST", "").strip()
# Warn this many days before the HTTPS certificate expires. 0: don't check.
CERT_WARN_DAYS = int(os.environ.get("CERT_WARN_DAYS", "21"))
# Where the Site check page links for help. Point it at your own copy of the docs if you keep one.
DOCS_URL = os.environ.get("SYLLABRARY_DOCS_URL", "https://mrothlis.github.io/syllabrary/").strip().rstrip("/") + "/"

# --- Integrations -----------------------------------------------------------
# Most settings below (not addresses, folders or secrets) can also be changed by
# an administrator on the Connections page (/manage/connections/), which stores
# the new value in the database. See docs/connections.md.
# Where the schedule comes from: sql (read-only views IT staff provide), banner_ssb (Banner 9
# public class search), csv (files in SIS_CSV_DIR, or uploaded on the Import schedule page) or an
# add-on adapter. The default, csv, needs no connection, so a new install can start with uploads.
SIS_ADAPTER = os.environ.get("SIS_ADAPTER", "csv")
# false pauses the scheduled sync_sis (it then changes nothing). Can also be changed on the Connections page.
SIS_SYNC_ENABLED = env_bool("SIS_SYNC_ENABLED", True)
# SIS_ADAPTER=sql: a read-only database account (written like DATABASE_URL) and the two SELECTs.
SIS_DATABASE_URL = os.environ.get("SIS_DATABASE_URL", "")
SIS_TERMS_QUERY = os.environ.get("SIS_TERMS_QUERY", "")  # default: SELECT * FROM syllabrary_terms
SIS_SECTIONS_QUERY = os.environ.get("SIS_SECTIONS_QUERY", "")  # default: SELECT * FROM syllabrary_sections
# No default: an install never loads the bundled sample schedule by accident.
SIS_CSV_DIR = os.environ.get("SIS_CSV_DIR", "")
# Which terms a sync without --term updates, as a comma-separated list of term codes.
# Empty: every term in the views or CSV files, or (Banner) every term that has not ended.
SIS_SYNC_TERMS = env_list("SIS_SYNC_TERMS")
# When the nightly sync is scheduled (HH:MM, in TIME_ZONE), so the Schedule sync page can say
# when the next one runs and warn when one is late. Syllabrary can't read cron or Task Scheduler.
SIS_SYNC_TIME = os.environ.get("SIS_SYNC_TIME", "")
ETHOS_API_KEY = os.environ.get("ETHOS_API_KEY", "")
ETHOS_BASE_URL = os.environ.get("ETHOS_BASE_URL", "https://integrate.elluciancloud.com")

# Banner 9 Self-Service public class search (SIS_ADAPTER=banner_ssb).
# Get approval from whoever runs the Banner before enabling. See docs/sis-adapters.md.
BANNER_SSB_URL = os.environ.get("BANNER_SSB_URL", "")
BANNER_SSB_DELAY = float(os.environ.get("BANNER_SSB_DELAY", "1.0"))
BANNER_SSB_DESCRIPTIONS = env_bool("BANNER_SSB_DESCRIPTIONS", False)
BANNER_SSB_OUTCOMES = env_bool("BANNER_SSB_OUTCOMES", False)
# Tries again after a dropped connection, a timeout or a server error, waiting longer each time.
BANNER_SSB_RETRIES = int(os.environ.get("BANNER_SSB_RETRIES", "4"))
# Folder for saved copies of Banner's data. When set, `download_banner` saves each
# term there and `sync_sis` reads the saved copy instead of asking Banner.
BANNER_SSB_SNAPSHOT_DIR = os.environ.get("BANNER_SSB_SNAPSHOT_DIR", "")

# Course descriptions that need a separate request per course (Banner class search):
# new courses are always fetched; older ones are re-checked a few at a time.
SIS_DESCRIPTION_REFRESH_DAYS = int(os.environ.get("SIS_DESCRIPTION_REFRESH_DAYS", "30"))
SIS_DESCRIPTION_REFRESH_PER_RUN = int(os.environ.get("SIS_DESCRIPTION_REFRESH_PER_RUN", "50"))

# --- Instructor directory ----------------------------------------------------
# The IT department's authoritative table of instructors: ID, email, and the value single
# sign-on sends. Refreshed at the end of every sync_sis (or by sync_directory).
# Empty INSTRUCTOR_DIRECTORY_SOURCE turns it off. See docs/instructor-directory.md.
INSTRUCTOR_DIRECTORY_SOURCE = os.environ.get("INSTRUCTOR_DIRECTORY_SOURCE", "")  # csv, json or sql
# false stops the automatic refresh after each sync (the people already read stay).
INSTRUCTOR_DIRECTORY_ENABLED = env_bool("INSTRUCTOR_DIRECTORY_ENABLED", True)
# csv / json: a file path on the server, or an https:// address.
INSTRUCTOR_DIRECTORY_LOCATION = os.environ.get("INSTRUCTOR_DIRECTORY_LOCATION", "")
# Sent as the Authorization header to an https:// address, e.g. "Bearer abc123".
INSTRUCTOR_DIRECTORY_AUTH_HEADER = os.environ.get("INSTRUCTOR_DIRECTORY_AUTH_HEADER", "")
# json: where the list is, when it is inside an object, e.g. "data" or "results.people".
INSTRUCTOR_DIRECTORY_JSON_KEY = os.environ.get("INSTRUCTOR_DIRECTORY_JSON_KEY", "")
# sql: a read-only database account, written like DATABASE_URL, and the SELECT to run.
INSTRUCTOR_DIRECTORY_DATABASE_URL = os.environ.get("INSTRUCTOR_DIRECTORY_DATABASE_URL", "")
INSTRUCTOR_DIRECTORY_QUERY = os.environ.get("INSTRUCTOR_DIRECTORY_QUERY", "")
# The column that holds each value (letter case doesn't matter).
INSTRUCTOR_DIRECTORY_COLUMN_ID = os.environ.get("INSTRUCTOR_DIRECTORY_COLUMN_ID", "instructor_id")
INSTRUCTOR_DIRECTORY_COLUMN_EMAIL = os.environ.get("INSTRUCTOR_DIRECTORY_COLUMN_EMAIL", "email")
INSTRUCTOR_DIRECTORY_COLUMN_SSO_ID = os.environ.get("INSTRUCTOR_DIRECTORY_COLUMN_SSO_ID", "sso_id")
INSTRUCTOR_DIRECTORY_COLUMN_FIRST_NAME = os.environ.get("INSTRUCTOR_DIRECTORY_COLUMN_FIRST_NAME", "first_name")
INSTRUCTOR_DIRECTORY_COLUMN_LAST_NAME = os.environ.get("INSTRUCTOR_DIRECTORY_COLUMN_LAST_NAME", "last_name")
INSTRUCTOR_DIRECTORY_COLUMN_NAME = os.environ.get("INSTRUCTOR_DIRECTORY_COLUMN_NAME", "name")
# Which single sign-on value the sso_id column holds: uid (the stable ID sign-in
# uses: SAML NameID or SSO_ATTR_UID, OIDC sub), email, employee_id, or the name
# of any other SAML attribute or OIDC claim.
INSTRUCTOR_DIRECTORY_SSO_VALUE = os.environ.get("INSTRUCTOR_DIRECTORY_SSO_VALUE", "uid")
# Match a schedule instructor to a directory row by name when nothing better is
# available and the name is unique on both sides. Administrators can check these.
INSTRUCTOR_DIRECTORY_MATCH_BY_NAME = env_bool("INSTRUCTOR_DIRECTORY_MATCH_BY_NAME", True)
# Replace an instructor's email with the directory's when they differ.
INSTRUCTOR_DIRECTORY_UPDATE_EMAILS = env_bool("INSTRUCTOR_DIRECTORY_UPDATE_EMAILS", True)

# --- Department table -------------------------------------------------------
# Which department and college own each subject (or one course). Read after every
# sync_sis (or by sync_departments) and only fills gaps: choices made on the
# Departments page always win. See docs/departments.md.
#   sis  (default) the SIS course catalog, e.g. Banner class search; nothing to set up
#   csv, json or sql  the IT department's official table, set up like the instructor directory
#   off  departments are managed by hand only
DEPARTMENT_SOURCE = os.environ.get("DEPARTMENT_SOURCE", "sis")
DEPARTMENT_SOURCE_LOCATION = os.environ.get("DEPARTMENT_SOURCE_LOCATION", "")
DEPARTMENT_SOURCE_AUTH_HEADER = os.environ.get("DEPARTMENT_SOURCE_AUTH_HEADER", "")
DEPARTMENT_SOURCE_JSON_KEY = os.environ.get("DEPARTMENT_SOURCE_JSON_KEY", "")
DEPARTMENT_SOURCE_DATABASE_URL = os.environ.get("DEPARTMENT_SOURCE_DATABASE_URL", "")
DEPARTMENT_SOURCE_QUERY = os.environ.get("DEPARTMENT_SOURCE_QUERY", "")
DEPARTMENT_SOURCE_COLUMN_SUBJECT = os.environ.get("DEPARTMENT_SOURCE_COLUMN_SUBJECT", "subject")
DEPARTMENT_SOURCE_COLUMN_COURSE_NUMBER = os.environ.get("DEPARTMENT_SOURCE_COLUMN_COURSE_NUMBER", "course_number")
DEPARTMENT_SOURCE_COLUMN_DEPARTMENT = os.environ.get("DEPARTMENT_SOURCE_COLUMN_DEPARTMENT", "department")
DEPARTMENT_SOURCE_COLUMN_COLLEGE = os.environ.get("DEPARTMENT_SOURCE_COLUMN_COLLEGE", "college")

# --- Single sign-on ---------------------------------------------------
# SSO_PROTOCOL=saml or oidc turns it on; LOCAL_LOGIN=admins-only then limits
# username/password sign-in to superuser (break-glass) accounts. Every other
# SSO_* setting is described in config/sso.py and docs/single-sign-on.md.
from . import sso as _sso  # noqa: E402

globals().update(_sso.build())
if SSO_PROTOCOL == "saml":  # noqa: F821 (set by the line above)
    INSTALLED_APPS.append("allauth.socialaccount.providers.saml")

# django-allauth is used only for single sign-on: no sign-up, password reset or
# email confirmation pages of its own. Syllabrary matches and creates accounts
# itself (syllabrary/sso.py), so allauth's sign-up form is never shown.
SOCIALACCOUNT_ADAPTER = "syllabrary.sso.SocialAccountAdapter"
ACCOUNT_ADAPTER = "syllabrary.sso.AccountAdapter"
SOCIALACCOUNT_ONLY = True
ACCOUNT_EMAIL_VERIFICATION = "none"
SOCIALACCOUNT_EMAIL_VERIFICATION = "none"
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False
SOCIALACCOUNT_STORE_TOKENS = False
SOCIALACCOUNT_LOGIN_ON_GET = False
ACCOUNT_LOGOUT_REDIRECT_URL = LOGOUT_REDIRECT_URL
if env_bool("DJANGO_BEHIND_HTTPS_PROXY", False):
    ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"
