"""Connection settings an administrator can change on the Connections page.

Every connection setting starts as a server setting (an environment variable,
see .env.example). The settings listed in ``EDITABLE`` can also be changed on
the Connections page: the new value is stored in the database
(``ConnectionSetting``), wins over the server setting, and is recorded in the
audit trail. "Go back to the server setting" deletes the stored value.

Only settings that are safe to change from a web page are listed. Passwords,
keys, client secrets and database addresses are never stored or shown here;
the page says only whether they are set. Settings that decide what the server
connects to (addresses, folders, the sign-in protocol) or that could weaken
sign-in or the records kept stay server-only: the page shows them read-only
with a pointer to docs/connections.md.

Code that reads one of these settings calls ``value("NAME")`` instead of
``settings.NAME``.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from email.utils import parseaddr
from typing import Any
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import timezone

log = logging.getLogger(__name__)

PERMISSION = "syllabrary.manage_connections"


def _code_list(values: list[str]) -> None:
    from integrations.sis.columns import CODE_CHARS_HELP, is_code

    bad = [v for v in values if not is_code(v)]
    if bad:
        raise ValidationError(f"Term codes use only {CODE_CHARS_HELP}. Check: {', '.join(bad[:5])}.")


def _email_list(values: list[str]) -> None:
    for v in values:
        try:
            validate_email(v)
        except ValidationError:
            raise ValidationError(f"{v!r} is not an email address.") from None


DOMAIN = re.compile(r"(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def _domains(values: list[str]) -> None:
    bad = [v for v in values if not DOMAIN.fullmatch(v)]
    if bad:
        raise ValidationError(f"Not an email domain: {', '.join(bad[:5])}. Write it like example.edu.")
    if not values and getattr(settings, "SSO_ENABLED", False) and not getattr(settings, "SSO_ALLOW_ANY_DOMAIN", False):
        raise ValidationError(
            "With single sign-on turned on, at least one domain is required, so only your own accounts get in. "
            "(Allowing every domain is a server-only setting, SSO_ALLOW_ANY_DOMAIN.)"
        )


def _time(value: str) -> None:
    if value and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", value):
        raise ValidationError("Write the time as HH:MM on a 24-hour clock, for example 02:15, or leave it empty.")


def _sender(value: str) -> None:
    _, address = parseaddr(value)
    try:
        validate_email(address)
    except ValidationError:
        raise ValidationError(
            "Write an email address, or a name and address like: Syllabus <noreply@example.edu>."
        ) from None


def _column(value: str) -> None:
    if any(c in value for c in ",;\n\r\t"):
        raise ValidationError("A column name can't contain commas, semicolons, tabs or line breaks.")


def _names(values: list[str]) -> None:
    if not values:
        raise ValidationError("List at least one name.")


@dataclass(frozen=True)
class Setting:
    """One setting that can be changed on the Connections page."""

    name: str
    connection: str
    label: str
    help: str
    kind: str = "text"  # bool, int, float, text, list, time, choice
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None
    max_length: int = 200
    required: bool = False
    # Changes who can sign in, or which account a sign-in gets: superusers only.
    sign_in: bool = False
    validator: Callable[[Any], None] | None = None
    # Reads the server setting, when it isn't simply settings.<name>.
    getter: Callable[[], Any] | None = None
    default: Any = None
    # Shown under the field: how far the change reaches.
    note: str = ""

    def server_value(self) -> Any:
        if self.getter is not None:
            return self.getter()
        return getattr(settings, self.name, self.default)

    def form_field(self) -> forms.Field:
        common = {"label": self.label, "help_text": self.help, "required": self.required}
        if self.kind == "bool":
            return forms.BooleanField(**{**common, "required": False})
        if self.kind == "int":
            return forms.IntegerField(min_value=self.minimum, max_value=self.maximum, **common)
        if self.kind == "float":
            return forms.FloatField(min_value=self.minimum, max_value=self.maximum, **common)
        if self.kind == "choice":
            return forms.ChoiceField(choices=self.choices, **common)
        if self.kind == "list":
            return forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=2000, strip=True, **common)
        return forms.CharField(max_length=self.max_length, strip=True, **common)

    def to_form(self, value: Any) -> Any:
        if self.kind == "list":
            return "\n".join(value or [])
        return value

    def from_form(self, raw: Any) -> Any:
        if self.kind == "list":
            parts = [p.strip() for p in re.split(r"[,\n]", raw or "") if p.strip()]
            if self.name in LOWERCASE:
                parts = [p.lower().lstrip("@") for p in parts]
            return list(dict.fromkeys(parts))
        if self.kind == "bool":
            return bool(raw)
        if self.kind == "text" or self.kind == "time":
            return (raw or "").strip()
        return raw

    def check(self, value: Any) -> None:
        if self.kind == "time":
            _time(value)
        if self.validator is not None:
            self.validator(value)

    def display(self, value: Any) -> str:
        if self.kind == "bool":
            return "On" if value else "Off"
        if self.kind == "list":
            return ", ".join(value or []) or "(none)"
        if self.kind == "choice":
            return dict(self.choices).get(value, str(value))
        if value in (None, ""):
            return "(empty)"
        return str(value)


LOWERCASE = {"SSO_ALLOWED_EMAIL_DOMAINS", "ALERT_EMAILS"}


def _sso_names(key: str) -> Callable[[], list[str]]:
    return lambda: list((getattr(settings, "SSO_ATTRIBUTES", {}) or {}).get(key, []))


def _department_column(field_name: str, default: str, label: str, help_text: str) -> Setting:
    return Setting(
        f"DEPARTMENT_SOURCE_COLUMN_{field_name}",
        "departments",
        label,
        f"{help_text} Used for the department table and for CSV uploads. Letter case doesn't matter. "
        f"Default: {default}.",
        max_length=100,
        required=field_name in ("SUBJECT", "DEPARTMENT"),
        validator=_column,
        default=default,
    )


def _directory_column(field_name: str, default: str) -> Setting:
    labels = {
        "ID": ("Instructor ID column", "Holds the ID your SIS uses for each instructor (required)."),
        "EMAIL": ("Email column", "Holds each instructor's institutional email address."),
        "SSO_ID": ("Sign-in ID column", "Holds the value single sign-on sends (see Sign-in ID holds, below)."),
        "FIRST_NAME": ("First name column", ""),
        "LAST_NAME": ("Last name column", ""),
        "NAME": ("Full name column", "Used when there are no first and last name columns."),
    }
    label, help_text = labels[field_name]
    return Setting(
        f"INSTRUCTOR_DIRECTORY_COLUMN_{field_name}",
        "directory",
        label,
        (help_text + " " if help_text else "") + f"Letter case doesn't matter. Default: {default}.",
        max_length=100,
        required=field_name == "ID",
        validator=_column,
        sign_in=field_name in ("ID", "EMAIL", "SSO_ID"),
        default=default,
    )


SSO_VALUE_CHOICES = (
    ("uid", "The stable sign-in ID (SAML NameID or subject ID, OIDC sub)"),
    ("email", "Email address"),
    ("employee_id", "Employee ID"),
)

EDITABLE: list[Setting] = [
    # --- Class schedule ---------------------------------------------------------------
    Setting(
        "SIS_SYNC_ENABLED",
        "schedule",
        "Automatic schedule sync is on",
        "Off pauses the nightly sync_sis job: it still runs on its schedule but changes nothing (it still "
        "refreshes the instructor directory). Run now on this page works either way.",
        kind="bool",
        default=True,
    ),
    Setting(
        "SIS_SYNC_TERMS",
        "schedule",
        "Terms to sync",
        "Term codes, one per line or separated by commas. Empty: every term in the CSV files, or for Banner "
        "every term that has not ended.",
        kind="list",
        validator=_code_list,
    ),
    Setting(
        "BANNER_SSB_DESCRIPTIONS",
        "schedule",
        "Fetch course descriptions from Banner",
        "Banner class search only. One extra request per new course.",
        kind="bool",
        default=False,
    ),
    Setting(
        "BANNER_SSB_OUTCOMES",
        "schedule",
        "Fetch learning outcomes from Banner",
        "Banner class search only, from each course's Syllabus tab. One extra request per new course.",
        kind="bool",
        default=False,
    ),
    Setting(
        "BANNER_SSB_DELAY",
        "schedule",
        "Seconds between Banner requests",
        "Banner class search only. Keeps the load on Banner low; at least 0.5.",
        kind="float",
        minimum=0.5,
        maximum=30,
        required=True,
        default=1.0,
    ),
    Setting(
        "SIS_DESCRIPTION_REFRESH_DAYS",
        "schedule",
        "Re-check descriptions older than (days)",
        "Course descriptions and outcomes fetched longer ago than this are fetched again, a few at a time.",
        kind="int",
        minimum=1,
        maximum=3650,
        required=True,
        default=30,
    ),
    Setting(
        "SIS_DESCRIPTION_REFRESH_PER_RUN",
        "schedule",
        "Descriptions to re-check per sync",
        "How many older descriptions each sync re-checks. 0 re-checks none.",
        kind="int",
        minimum=0,
        maximum=5000,
        required=True,
        default=50,
    ),
    # --- Instructor directory -----------------------------------------------------------
    Setting(
        "INSTRUCTOR_DIRECTORY_ENABLED",
        "directory",
        "Automatic directory refresh is on",
        "Off stops the refresh after each schedule sync. The people already read stay, "
        "and single sign-on keeps using them. Refresh now and CSV upload on this page work either way.",
        kind="bool",
        default=True,
    ),
    _directory_column("ID", "instructor_id"),
    _directory_column("EMAIL", "email"),
    _directory_column("SSO_ID", "sso_id"),
    _directory_column("FIRST_NAME", "first_name"),
    _directory_column("LAST_NAME", "last_name"),
    _directory_column("NAME", "name"),
    Setting(
        "INSTRUCTOR_DIRECTORY_SSO_VALUE",
        "directory",
        "Sign-in ID holds",
        "Which value single sign-on sends is in the sign-in ID column. For any other SAML attribute or OIDC "
        "claim, set INSTRUCTOR_DIRECTORY_SSO_VALUE in the server settings.",
        kind="choice",
        choices=SSO_VALUE_CHOICES,
        required=True,
        sign_in=True,
        default="uid",
    ),
    Setting(
        "INSTRUCTOR_DIRECTORY_JSON_KEY",
        "directory",
        "JSON list key",
        "JSON sources only: where the list of people is, when it is inside an object (for example data or "
        "results.people). Empty when the JSON is the list itself.",
        max_length=100,
    ),
    Setting(
        "INSTRUCTOR_DIRECTORY_MATCH_BY_NAME",
        "directory",
        "Match by name as a last resort",
        "When no ID or email matches and the name is unique on both sides. You can check these matches on "
        "the Instructor directory page.",
        kind="bool",
        sign_in=True,
        default=True,
    ),
    Setting(
        "INSTRUCTOR_DIRECTORY_UPDATE_EMAILS",
        "directory",
        "Use the directory's email address",
        "Replace an instructor's email with the directory's when they differ.",
        kind="bool",
        sign_in=True,
        default=True,
    ),
    # --- Department table -----------------------------------------------------------------
    _department_column("SUBJECT", "subject", "Subject column", "Holds the subject prefix, e.g. ENGL (required)."),
    _department_column(
        "COURSE_NUMBER",
        "course_number",
        "Course number column",
        "Only for a course that belongs to a different department from the rest of its subject.",
    ),
    _department_column("DEPARTMENT", "department", "Department column", "Holds the department name (required)."),
    _department_column("COLLEGE", "college", "College column", "Holds the college or school name."),
    Setting(
        "DEPARTMENT_SOURCE_JSON_KEY",
        "departments",
        "JSON list key",
        "JSON sources only: where the list of rows is, when it is inside an object (for example data). "
        "Empty when the JSON is the list itself.",
        max_length=100,
    ),
    # --- Single sign-on (superusers only) -------------------------------------------------
    Setting(
        "SSO_BUTTON_LABEL",
        "sso",
        "Sign-in button text",
        "What the single sign-on button says.",
        max_length=100,
        required=True,
        default="Sign in with your institutional account",
    ),
    Setting(
        "SSO_ALLOWED_EMAIL_DOMAINS",
        "sso",
        "Allowed email domains",
        "Only people with an email address at one of these domains can sign in (subdomains count). One per "
        "line, like example.edu.",
        kind="list",
        sign_in=True,
        validator=_domains,
    ),
    Setting(
        "SSO_ALLOWED_GROUPS",
        "sso",
        "Allowed groups",
        "If any are listed, only people single sign-on puts in at least one of these groups or affiliations "
        "can sign in. Empty: everyone at the allowed domains.",
        kind="list",
        sign_in=True,
    ),
    Setting(
        "SSO_ADMIN_GROUPS",
        "sso",
        "Administrator groups",
        "People in one of these groups become Syllabrary administrators at sign-in, and stop being "
        "administrators when they leave the group. Empty: administrators are set by hand. Superusers never change.",
        kind="list",
        sign_in=True,
    ),
    Setting(
        "SSO_AUTO_CREATE_USERS",
        "sso",
        "Create accounts for new people",
        "Give an account to someone who signs in but matches no instructor or existing account (chairs, staff, "
        "new hires). Off: they are turned away with a note to ask an administrator.",
        kind="bool",
        sign_in=True,
        default=True,
    ),
    *[
        Setting(
            f"SSO_ATTR_{key.upper()}",
            "sso",
            label,
            "Attribute (SAML) or claim (OIDC) names to look for, in order, one per line.",
            kind="list",
            sign_in=True,
            validator=_names,
            getter=_sso_names(key),
            note="Used when someone signs in. Accounts already linked keep their link.",
        )
        for key, label in (
            ("email", "Email attribute names"),
            ("first_name", "First name attribute names"),
            ("last_name", "Last name attribute names"),
            ("full_name", "Full name attribute names"),
            ("employee_id", "Employee ID attribute names"),
            ("groups", "Group attribute names"),
        )
    ],
    # --- Email and alerts --------------------------------------------------------------
    Setting(
        "HEALTH_ALERTS_ENABLED",
        "email",
        "Health alert emails are on",
        "Off: the hourly check_health still checks and records problems for the Site check page, but emails nobody.",
        kind="bool",
        default=True,
    ),
    Setting(
        "ALERT_EMAILS",
        "email",
        "Who gets health alerts",
        "Email addresses, one per line. Empty: every active superuser with an email address.",
        kind="list",
        validator=_email_list,
    ),
    Setting(
        "DEFAULT_FROM_EMAIL",
        "email",
        "Sender address",
        "The From address on Syllabrary's email. Use the one your IT department approved for the relay.",
        max_length=254,
        required=True,
        validator=_sender,
    ),
    Setting(
        "ALERT_REPEAT_HOURS",
        "email",
        "Repeat an alert every (hours)",
        "An alert that is still a problem is sent again after this many hours.",
        kind="int",
        minimum=1,
        maximum=24 * 14,
        required=True,
        default=24,
    ),
    # --- Scheduled jobs ---------------------------------------------------------------
    Setting(
        "SIS_SYNC_TIME",
        "jobs",
        "Nightly sync time (HH:MM)",
        "When your scheduler runs sync_sis, so pages can say when the next sync is due and warn when one is "
        "late. Empty: guessed from the last syncs.",
        kind="time",
        max_length=5,
        note="This only tells Syllabrary the time. To move the job itself, change the scheduled task "
        "(cron, systemd timer or Task Scheduler).",
    ),
    Setting(
        "BACKUP_MAX_AGE_HOURS",
        "jobs",
        "Warn when the newest backup is older than (hours)",
        "0: don't check, for example when your database platform makes the backups.",
        kind="int",
        minimum=0,
        maximum=24 * 30,
        required=True,
        default=26,
    ),
    Setting(
        "CERT_WARN_DAYS",
        "jobs",
        "Warn before the HTTPS certificate expires (days)",
        "0: don't check the certificate.",
        kind="int",
        minimum=0,
        maximum=365,
        required=True,
        default=21,
    ),
]

BY_NAME = {s.name: s for s in EDITABLE}


def for_connection(key: str) -> list[Setting]:
    return [s for s in EDITABLE if s.connection == key]


# --- Reading values -------------------------------------------------------------------


def _stored() -> dict[str, Any]:
    from .models import ConnectionSetting

    try:
        return dict(ConnectionSetting.objects.values_list("name", "value"))
    except Exception as exc:  # before migrate, or no database access in this context
        log.debug("connection settings not read from the database: %s", exc)
        return {}


def _one(name: str):
    from .models import ConnectionSetting

    try:
        return ConnectionSetting.objects.filter(name=name).values_list("value", flat=True).first()
    except Exception as exc:
        log.debug("connection setting %s not read from the database: %s", name, exc)
        return None


def value(name: str) -> Any:
    """The setting's current value: changed on the Connections page, or else the server setting."""
    setting = BY_NAME.get(name)
    if setting is None:
        return getattr(settings, name)
    stored = _one(name)
    return setting.server_value() if stored is None else stored


def values(names) -> dict[str, Any]:
    """Several settings at once, with one database query."""
    stored = _stored()
    return {n: stored[n] if n in stored else BY_NAME[n].server_value() for n in names}


def sso_attributes() -> dict[str, list[str]]:
    """settings.SSO_ATTRIBUTES with any names changed on the Connections page."""
    names = dict(getattr(settings, "SSO_ATTRIBUTES", {}) or {})
    stored = _stored()
    for key in list(names):
        changed = stored.get(f"SSO_ATTR_{key.upper()}")
        if changed:
            names[key] = list(changed)
    return names


@dataclass
class Current:
    setting: Setting
    value: Any
    server: Any
    changed_by: str = ""
    changed_at: Any = None
    can_edit: bool = True

    @property
    def overridden(self) -> bool:
        return self.changed_at is not None

    @property
    def shown(self) -> str:
        return self.setting.display(self.value)

    @property
    def server_shown(self) -> str:
        return self.setting.display(self.server)


def current(key: str, user) -> list[Current]:
    """Each setting of a connection with its value and where the value comes from."""
    from .models import ConnectionSetting

    rows = {r.name: r for r in ConnectionSetting.objects.filter(name__in=[s.name for s in for_connection(key)])}
    out = []
    for s in for_connection(key):
        row = rows.get(s.name)
        server = s.server_value()
        out.append(
            Current(
                s,
                row.value if row else server,
                server,
                row.changed_by if row else "",
                row.changed_at if row else None,
                can_edit=may_edit(user, s),
            )
        )
    return out


# --- Changing values ------------------------------------------------------------------


def may_manage(user) -> bool:
    """Superusers, and administrators given the "Can see and manage connections" permission."""
    return bool(
        user.is_authenticated and user.is_active and user.is_staff and (user.is_superuser or user.has_perm(PERMISSION))
    )


def may_edit(user, setting: Setting) -> bool:
    return may_manage(user) and (user.is_superuser or not setting.sign_in)


def build_form(key: str, user, data=None):
    """A form with the settings of one connection that this person may change."""
    items = [c for c in current(key, user) if c.can_edit]
    form = forms.Form(data)
    for c in items:
        form.fields[c.setting.name] = c.setting.form_field()
        form.fields[c.setting.name].initial = c.setting.to_form(c.value)
    form.items = items
    return form


def save_form(form, request) -> list[str]:
    """Store what changed (after checking it). Returns the labels changed; adds errors to the form."""
    from . import audit
    from .models import ConnectionSetting

    changed: list[tuple[Setting, Any, Any]] = []
    for c in form.items:
        s = c.setting
        new = s.from_form(form.cleaned_data.get(s.name))
        try:
            s.check(new)
        except ValidationError as exc:
            form.add_error(s.name, exc)
            continue
        if new != c.value:
            changed.append((s, c.value, new))
    if form.errors:
        return []
    who = request.user.get_username()[:150]
    for s, old, new in changed:
        if new == s.server_value():
            ConnectionSetting.objects.filter(name=s.name).delete()
        else:
            ConnectionSetting.objects.update_or_create(
                name=s.name, defaults={"value": new, "changed_by": who, "changed_at": timezone.now()}
            )
        audit.record(
            "connection.setting_changed",
            request,
            connection=s.connection,
            setting=s.name,
            old=s.display(old)[:200],
            new=s.display(new)[:200],
        )
    return [s.label for s, _, _ in changed]


def reset(name: str, request) -> Setting | None:
    """Go back to the server setting. Returns the setting, or None if there was nothing to undo."""
    from . import audit
    from .models import ConnectionSetting

    s = BY_NAME.get(name)
    if s is None or not may_edit(request.user, s):
        return None
    row = ConnectionSetting.objects.filter(name=name).first()
    if row is None:
        return None
    row.delete()
    audit.record(
        "connection.setting_reset",
        request,
        connection=s.connection,
        setting=s.name,
        old=s.display(row.value)[:200],
        new=s.display(s.server_value())[:200],
    )
    return s


# --- Server-only settings, shown read-only ----------------------------------------------------


@dataclass(frozen=True)
class ServerSetting:
    """A setting that can only be changed in the server settings, shown on the page read-only."""

    name: str
    connection: str
    label: str
    why: str = ""
    secret: bool = False  # shown only as "Set" or "Not set"
    names: tuple[str, ...] = field(default_factory=tuple)  # other environment variables that also set it

    def is_set(self) -> bool:
        for n in (self.name, *self.names):
            if (os.environ.get(n) or "").strip() or (os.environ.get(f"{n}_FILE") or "").strip():
                return True
        return bool(getattr(settings, self.name, ""))

    def shown(self) -> str:
        if self.secret:
            return "Set" if self.is_set() else "Not set"
        value = getattr(settings, self.name, None)
        if value is None:
            value = os.environ.get(self.name, "")
        if isinstance(value, bool):
            return "On" if value else "Off"
        if isinstance(value, (list, tuple)):
            return ", ".join(str(v) for v in value) or "(none)"
        return safe_text(str(value)) or "(empty)"


def safe_text(value: str) -> str:
    """A setting value fit to show: a web address loses any user name, password and query."""
    parts = urlsplit(value)
    if parts.scheme and parts.netloc:
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
        return f"{parts.scheme}://{host}{port}{parts.path}"
    return value


SAFETY = {
    "address": "Decides what the server connects to or reads, so only someone with access to the server changes it.",
    "secret": "A password, key or secret: kept in the server settings or secret store, never shown.",
    "sign_in": "Could let people in who shouldn't be, so only someone with access to the server changes it.",
    "startup": "Read when Syllabrary starts; changing it needs a restart.",
    "records": "Decides which records are deleted, so it follows your records retention schedule.",
}

SERVER_ONLY: list[ServerSetting] = [
    ServerSetting("SIS_ADAPTER", "schedule", "Where the schedule comes from", SAFETY["address"]),
    ServerSetting("SIS_DATABASE_URL", "schedule", "Database account", SAFETY["secret"], secret=True),
    ServerSetting("SIS_TERMS_QUERY", "schedule", "Terms query", SAFETY["address"]),
    ServerSetting("SIS_SECTIONS_QUERY", "schedule", "Sections query", SAFETY["address"]),
    ServerSetting("BANNER_SSB_URL", "schedule", "Banner class search address", SAFETY["address"]),
    ServerSetting("BANNER_SSB_SNAPSHOT_DIR", "schedule", "Saved Banner copy folder", SAFETY["address"]),
    ServerSetting("BANNER_SSB_RETRIES", "schedule", "Banner retries", SAFETY["address"]),
    ServerSetting("SIS_CSV_DIR", "schedule", "CSV folder (fallback)", SAFETY["address"]),
    ServerSetting("ETHOS_API_KEY", "schedule", "Ethos API key", SAFETY["secret"], secret=True),
    ServerSetting("INSTRUCTOR_DIRECTORY_SOURCE", "directory", "Kind of source", SAFETY["address"]),
    ServerSetting("INSTRUCTOR_DIRECTORY_LOCATION", "directory", "File path or web address", SAFETY["address"]),
    ServerSetting(
        "INSTRUCTOR_DIRECTORY_AUTH_HEADER", "directory", "Web address authorization", SAFETY["secret"], secret=True
    ),
    ServerSetting("INSTRUCTOR_DIRECTORY_DATABASE_URL", "directory", "Database account", SAFETY["secret"], secret=True),
    ServerSetting("INSTRUCTOR_DIRECTORY_QUERY", "directory", "Database query", SAFETY["address"]),
    ServerSetting("DEPARTMENT_SOURCE", "departments", "Kind of source (sis, csv, json, sql or off)", SAFETY["address"]),
    ServerSetting("DEPARTMENT_SOURCE_LOCATION", "departments", "File path or web address", SAFETY["address"]),
    ServerSetting(
        "DEPARTMENT_SOURCE_AUTH_HEADER", "departments", "Web address authorization", SAFETY["secret"], secret=True
    ),
    ServerSetting("DEPARTMENT_SOURCE_DATABASE_URL", "departments", "Database account", SAFETY["secret"], secret=True),
    ServerSetting("DEPARTMENT_SOURCE_QUERY", "departments", "Database query", SAFETY["address"]),
    ServerSetting("SSO_PROTOCOL", "sso", "Protocol (saml or oidc)", SAFETY["startup"]),
    ServerSetting("LOCAL_LOGIN", "sso", "Who may use a password", SAFETY["sign_in"]),
    ServerSetting("SSO_ALLOW_ANY_DOMAIN", "sso", "Allow every email domain", SAFETY["sign_in"]),
    ServerSetting("SSO_LINK_SUPERUSERS", "sso", "Link sign-ins to superusers by email", SAFETY["sign_in"]),
    ServerSetting("SSO_LINK_STAFF_BY_EMAIL", "sso", "Link sign-ins to administrators by email", SAFETY["sign_in"]),
    ServerSetting("SSO_OIDC_REQUIRE_EMAIL_VERIFIED", "sso", "OIDC: require a verified email", SAFETY["sign_in"]),
    ServerSetting("SSO_ATTR_UID", "sso", "Stable sign-in ID attribute", SAFETY["sign_in"]),
    ServerSetting("SSO_OIDC_ISSUER", "sso", "OIDC issuer", SAFETY["startup"]),
    ServerSetting("SSO_OIDC_CLIENT_ID", "sso", "OIDC client ID", SAFETY["startup"]),
    ServerSetting("SSO_OIDC_CLIENT_SECRET", "sso", "OIDC client secret", SAFETY["secret"], secret=True),
    ServerSetting("SSO_SAML_IDP_ENTITY_ID", "sso", "SAML: sign-in service entity ID", SAFETY["startup"]),
    ServerSetting("SSO_SAML_IDP_METADATA_URL", "sso", "SAML: sign-in service metadata", SAFETY["startup"]),
    ServerSetting("SSO_SAML_SP_KEY", "sso", "SAML: Syllabrary's signing key", SAFETY["secret"], secret=True),
    ServerSetting("EMAIL_HOST", "email", "Mail relay", SAFETY["address"]),
    ServerSetting("EMAIL_PORT", "email", "Mail relay port", SAFETY["address"]),
    ServerSetting("EMAIL_USE_TLS", "email", "STARTTLS", SAFETY["address"]),
    ServerSetting("EMAIL_USE_SSL", "email", "Implicit TLS", SAFETY["address"]),
    ServerSetting("EMAIL_HOST_USER", "email", "Relay user name", SAFETY["address"]),
    ServerSetting("EMAIL_HOST_PASSWORD", "email", "Relay password", SAFETY["secret"], secret=True),
    ServerSetting("SITE_URL", "email", "Site address in emails (SYLLABRARY_SITE_URL)", SAFETY["address"]),
    ServerSetting("AUDIT_RETENTION_DAYS", "jobs", "Keep audit events for (days)", SAFETY["records"]),
]


def server_only(key: str) -> list[ServerSetting]:
    return [s for s in SERVER_ONLY if s.connection == key]
