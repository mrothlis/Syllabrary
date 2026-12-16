"""The audit trail: who did what, and when.

Every event is written two ways:

1. One line on the ``syllabrary.audit`` logger, for example::

       audit event=syllabus.published user=jsmith ip=10.1.2.3 object="ENGL 1101, Spring 2027" id=412 version=2

   Logs go to standard output (and LOG_FILE, if set), so IT staff can keep
   them with other server logs or send them to a log system (SIEM).

2. A row in the database (``AuditEvent``), which administrators can search
   and export in the admin pages (Audit events). Rows are only ever added,
   and each carries a hash of itself and of the row before it, so
   ``manage.py verify_audit_log`` shows whether anyone changed or removed rows
   directly in the database. ``manage.py prune_audit_log`` removes rows older
   than AUDIT_RETENTION_DAYS (0, the default, keeps everything).

What is recorded: see docs/security.md, "Logs and the audit trail". Events come
from three places: explicit ``record()`` calls in views, signals on the models
that matter (templates, shared text, departments, settings, users and roles,
LMS registrations, published versions), and every management command run.

Passwords, session keys, tokens and syllabus text are never recorded.
"""

from __future__ import annotations

import contextvars
import getpass
import logging

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db import transaction
from django.dispatch import receiver

log = logging.getLogger("syllabrary.audit")

_current_request: contextvars.ContextVar = contextvars.ContextVar("syllabrary_audit_request", default=None)
_current_actor: contextvars.ContextVar = contextvars.ContextVar("syllabrary_audit_actor", default="")


class AuditContextMiddleware:
    """Remembers the current request, so model signals know who made a change."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _current_request.set(request)
        try:
            return self.get_response(request)
        finally:
            _current_request.reset(token)


def current_request():
    return _current_request.get()


def client_ip(request) -> str:
    """The visitor's network address, as the audit trail and sign-in throttling see it.

    Behind a reverse proxy (DJANGO_BEHIND_HTTPS_PROXY=true) each proxy appends
    the address it received the request from to X-Forwarded-For. With
    TRUSTED_PROXY_COUNT proxies in front of the app (default 1), the entry that
    many places from the end is the one the outermost trusted proxy saw;
    anything before it could have been written by the visitor. 0 ignores the
    header and uses the address of the connection itself.
    """
    if request is None:
        return ""
    trusted = getattr(settings, "TRUSTED_PROXY_COUNT", 1)
    if getattr(settings, "DJANGO_BEHIND_HTTPS_PROXY", False) and trusted > 0:
        forwarded = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if forwarded:
            # Fewer entries than proxies: the first is the furthest-out address there is.
            return forwarded[-min(trusted, len(forwarded))][:64]
    return request.META.get("REMOTE_ADDR", "")[:64]


def _quote(value) -> str:
    text = str(value).replace("\n", " ").replace("\r", " ")
    if not text or any(c in text for c in ' "='):
        text = '"' + text.replace('"', "'") + '"'
    return text[:300]


def _username(user) -> str:
    if user is not None and getattr(user, "pk", None):
        return getattr(user, "username", "") or ""
    return ""


def record(event: str, request=None, user=None, obj=None, include_ip: bool = True, **details) -> None:
    """Record one audit event. request and user default to the current request's.

    include_ip=False leaves out the network address, for events about people
    Syllabrary must not identify (students opening a syllabus from the LMS).
    """
    if request is None:
        request = current_request()
    if user is None and request is not None:
        user = getattr(request, "user", None)
    username = _username(user) or _current_actor.get()
    ip = client_ip(request) if include_ip else ""
    object_type = object_id = object_repr = ""
    if obj is not None:
        object_repr = str(obj)[:300]
        object_type = obj._meta.model_name if hasattr(obj, "_meta") else type(obj).__name__.lower()
        object_id = str(getattr(obj, "pk", "") or "")
    if "object" in details:
        object_repr = str(details.pop("object"))[:300]
    if "id" in details:
        object_id = str(details.pop("id"))[:64]
    clean = {k: str(v)[:500] for k, v in details.items()}

    fields = {"event": event, "user": username or "-", "ip": ip or "-"}
    if object_repr:
        fields["object"] = object_repr
    if object_id:
        fields["id"] = object_id
    fields.update(clean)
    log.info("audit " + " ".join(f"{k}={_quote(v)}" for k, v in fields.items()), extra={"audit": fields})

    _store(event, username, ip, object_type, object_id, object_repr, clean)


def _store(event, username, ip, object_type, object_id, object_repr, details) -> None:
    """Add the database row, chained to the previous one. Never breaks the action itself."""
    from .models import AuditChainHead, AuditEvent

    try:
        with transaction.atomic():  # a savepoint: a failure here leaves the caller's work intact
            head, _ = AuditChainHead.objects.select_for_update().get_or_create(pk=1)
            row = AuditEvent(
                event=event[:60],
                username=username[:150],
                ip=ip,
                object_type=object_type[:60],
                object_id=object_id[:64],
                object_repr=object_repr,
                details=details,
                prev_hash=head.last_hash,
            )
            row.hash = row.compute_hash()
            row.save()
            head.last_hash = row.hash
            head.save(update_fields=["last_hash"])
    except Exception as exc:  # e.g. before the first migration; the log line above still exists
        log.warning("audit event %s not stored in the database: %s", event, exc)


# --- Sign-in ---------------------------------------------------------------------


@receiver(user_logged_in)
def _logged_in(sender, request, user, **kwargs):
    how = "password"
    if request is not None:
        path = request.path or ""
        if path.startswith("/sso/"):
            how = "single sign-on"
        elif path.startswith("/lti/"):
            how = "LMS link"
    record("auth.login", request, user=user, method=how)


@receiver(user_logged_out)
def _logged_out(sender, request, user, **kwargs):
    record("auth.logout", request, user=user)


@receiver(user_login_failed)
def _login_failed(sender, credentials, request=None, **kwargs):
    # Only the username that was tried; never the password.
    from django.contrib.auth.models import AnonymousUser

    record("auth.login_failed", request, user=AnonymousUser(), username=(credentials or {}).get("username", "")[:150])


# --- Model changes ---------------------------------------------------------------
# Changes made in the admin pages are already recorded, with what changed, by
# Django's admin history (copied into the audit trail in apps.py). These signals
# catch the same models when they change anywhere else: management commands,
# the shell, or other code.

TRACKED = {
    "syllabrary": [
        "SyllabusTemplate",
        "TemplateSection",
        "SharedSection",
        "College",
        "Department",
        "CourseDepartment",
        "SiteSettings",
    ],
    "integrations": ["LTIPlatform", "LTIKey", "LTIUser"],
}
USER_FIELDS = ["username", "email", "first_name", "last_name", "is_active", "is_staff", "is_superuser", "password"]


def _in_admin() -> bool:
    request = current_request()
    return bool(request is not None and (request.path or "").startswith("/admin/"))


def _model_saved(sender, instance, created, raw=False, **kwargs):
    if raw or _in_admin():
        return
    record(f"data.{'added' if created else 'changed'}", obj=instance, model=sender._meta.model_name)


def _model_deleted(sender, instance, **kwargs):
    if _in_admin():
        return
    record("data.deleted", obj=instance, model=sender._meta.model_name)


def _version_created(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    record(
        "syllabus.version_created",
        obj=instance.syllabus,
        version=instance.number,
        by=_username(instance.published_by) or "system (shared text or template changed)",
    )


def _syllabus_deleted(sender, instance, **kwargs):
    record("syllabus.deleted", obj=instance)


def _user_pre_save(sender, instance, raw=False, **kwargs):
    if raw or not instance.pk:
        instance._audit_before = None
        return
    instance._audit_before = sender.objects.filter(pk=instance.pk).values(*USER_FIELDS).first()


def _user_saved(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    if created:
        record(
            "user.created",
            obj=instance,
            administrator=instance.is_staff,
            superuser=instance.is_superuser,
            can_use_password=instance.has_usable_password(),
        )
        return
    before = getattr(instance, "_audit_before", None) or {}
    changed = [f for f in USER_FIELDS if f in before and before[f] != getattr(instance, f)]
    if "password" in changed:
        changed.remove("password")
        if instance.has_usable_password():
            record("user.password_changed", obj=instance)
    for flag in ("is_active", "is_staff", "is_superuser"):
        if flag in changed:
            changed.remove(flag)
            record(f"user.{flag.removeprefix('is_')}_changed", obj=instance, now=getattr(instance, flag))
    if changed:
        record("user.changed", obj=instance, fields=",".join(changed))


def _user_deleted(sender, instance, **kwargs):
    record("user.deleted", obj=instance)


def _groups_changed(sender, instance, action, pk_set, model, **kwargs):
    if action not in ("post_add", "post_remove", "post_clear"):
        return
    names = ", ".join(sorted(str(o) for o in model.objects.filter(pk__in=pk_set or [])))
    record(f"user.groups_{action.removeprefix('post_')}", obj=instance, groups=names or "(all)")


def _chairs_changed(sender, instance, action, pk_set, model, reverse=False, **kwargs):
    if action not in ("post_add", "post_remove", "post_clear"):
        return
    others = ", ".join(sorted(str(o) for o in model.objects.filter(pk__in=pk_set or [])))
    key = "departments" if reverse else "chairs"
    record(f"department.chairs_{action.removeprefix('post_')}", obj=instance, **{key: others or "(all)"})


def _grant_details(grant) -> dict:
    try:
        scope = grant.scope
    except Exception:  # the syllabus or department is being deleted along with the grant
        scope = "(deleted)"
    return {
        "person": getattr(grant.user, "username", "") if grant.user_id else "",
        "scope": scope,
        "level": grant.level,
        "ends": grant.expires.isoformat() if grant.expires else "never",
        "note": grant.note,
    }


def _grant_saved(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    record("access.granted" if created else "access.changed", obj=instance, **_grant_details(instance))


def _grant_deleted(sender, instance, **kwargs):
    record("access.removed", object="access grant", id=instance.pk, **_grant_details(instance))


def connect_model_signals() -> None:
    from django.apps import apps
    from django.contrib.auth import get_user_model
    from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save

    for app_label, names in TRACKED.items():
        for name in names:
            model = apps.get_model(app_label, name)
            post_save.connect(_model_saved, sender=model, dispatch_uid=f"audit-save-{name}")
            post_delete.connect(_model_deleted, sender=model, dispatch_uid=f"audit-delete-{name}")
    post_save.connect(
        _version_created, sender=apps.get_model("syllabrary", "SyllabusVersion"), dispatch_uid="audit-version"
    )
    post_delete.connect(
        _syllabus_deleted, sender=apps.get_model("syllabrary", "Syllabus"), dispatch_uid="audit-syllabus-del"
    )
    User = get_user_model()
    pre_save.connect(_user_pre_save, sender=User, dispatch_uid="audit-user-pre")
    post_save.connect(_user_saved, sender=User, dispatch_uid="audit-user-save")
    post_delete.connect(_user_deleted, sender=User, dispatch_uid="audit-user-delete")
    m2m_changed.connect(_groups_changed, sender=User.groups.through, dispatch_uid="audit-user-groups")
    Grant = apps.get_model("syllabrary", "AccessGrant")
    post_save.connect(_grant_saved, sender=Grant, dispatch_uid="audit-grant-save")
    post_delete.connect(_grant_deleted, sender=Grant, dispatch_uid="audit-grant-delete")
    Department = apps.get_model("syllabrary", "Department")
    m2m_changed.connect(_chairs_changed, sender=Department.chairs.through, dispatch_uid="audit-chairs")


# --- Management commands ------------------------------------------------------------
# Every command that can change data (schedule syncs, imports, createsuperuser,
# changepassword, shell, ...) is recorded when it finishes, with its options.

READ_ONLY_COMMANDS = {
    "check",
    # Runs every hour and records its own events when it sends an alert.
    "check_health",
    "collectstatic",
    "diffsettings",
    "help",
    "makemigrations",
    "runserver",
    "showmigrations",
    # Asks the running site for a few pages after a deploy; changes nothing.
    "smoke_test",
    "sqlmigrate",
    "sqlsequencereset",
    "test",
    "verify_audit_log",
    "version",
}
SECRET_WORDS = ("password", "secret", "token", "key")


def _command_name(command) -> str:
    return type(command).__module__.rsplit(".", 1)[-1]


def install_command_hook() -> None:
    from django.core.management.base import BaseCommand

    if getattr(BaseCommand.execute, "_audited", False):
        return
    original = BaseCommand.execute

    def execute(self, *args, **options):
        name = _command_name(self)
        if name in READ_ONLY_COMMANDS:
            return original(self, *args, **options)
        try:
            os_user = getpass.getuser()
        except Exception:
            os_user = "unknown"
        token = _current_actor.set(f"command:{os_user}")
        outcome = "failed"
        try:
            result = original(self, *args, **options)
            outcome = "ok"
            return result
        finally:
            shown = {
                k: v
                for k, v in options.items()
                if v not in (None, False, [], "")
                and k not in {"verbosity", "settings", "pythonpath", "traceback", "no_color", "force_color"}
                and k not in {"skip_checks", "stdout", "stderr"}
                and not any(w in k.lower() for w in SECRET_WORDS)
                and k != "command"  # shell -c code can hold anything, including passwords
            }
            record(
                "command.run",
                command=name,
                args=" ".join(str(a) for a in args)[:300],
                options=", ".join(f"{k}={v}" for k, v in sorted(shown.items()))[:400],
                outcome=outcome,
            )
            _current_actor.reset(token)

    execute._audited = True
    BaseCommand.execute = execute


# --- Verifying the chain ------------------------------------------------------------


def verify_chain() -> tuple[int, list[str]]:
    """Recompute every stored event's hash in order. Returns (events checked, problems).

    Any edit to a stored event, or a removed event in the middle or at the end,
    is a problem. Old events removed by prune_audit_log are expected: the chain
    then starts at the oldest kept event.
    """
    from .models import AuditChainHead, AuditEvent

    problems = []
    previous = None
    count = 0
    for event in AuditEvent.objects.order_by("id").iterator():
        count += 1
        if event.compute_hash() != event.hash:
            problems.append(f"event {event.id} ({event.time:%Y-%m-%d %H:%M}, {event.event}) was changed")
        if previous is not None and event.prev_hash != previous.hash:
            problems.append(f"an event between {previous.id} and {event.id} is missing or was changed")
        previous = event
    head = AuditChainHead.objects.filter(pk=1).first()
    if previous is not None and head is not None and head.last_hash != previous.hash:
        problems.append(f"the newest event(s) after {previous.id} were removed")
    return count, problems
