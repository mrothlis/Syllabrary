from django.apps import AppConfig
from django.core import checks
from django.db.models.signals import post_delete, post_save, pre_save


def _shared_text_saving(sender, instance, raw=False, **kwargs):
    if raw:  # loaddata
        return
    from .versions import remember_old

    remember_old(instance)


def _shared_text_changed(sender, instance, raw=False, **kwargs):
    if raw:  # loaddata
        return
    from .versions import schedule_shared_text_refresh, scope_for

    scope = scope_for(instance, deleted="created" not in kwargs)
    if scope is not None:
        schedule_shared_text_refresh(scope)


def _admin_history(sender, instance, created, raw=False, **kwargs):
    """Copy every admin-page change (Django's admin history) into the audit log."""
    if raw or not created:
        return
    from .audit import record

    action = {1: "added", 2: "changed", 3: "deleted"}.get(instance.action_flag, "changed")
    model = instance.content_type.model if instance.content_type_id else ""
    record(
        f"admin.{action}",
        user=instance.user,
        model=model,
        object=instance.object_repr,
        id=instance.object_id or "",
        change=instance.get_change_message()[:200],
    )


def check_saml_libraries(app_configs=None, **kwargs):
    """SAML needs xmlsec and lxml built against the same libxml2, or nothing signs in."""
    from django.conf import settings

    if getattr(settings, "SSO_PROTOCOL", "") != "saml":
        return []
    fix = (
        "Reinstall matching versions: pip install --force-reinstall --no-cache-dir lxml xmlsec "
        "(see docs/single-sign-on.md, Troubleshooting)."
    )
    try:
        import lxml.etree
        import xmlsec
    except Exception as exc:  # ImportError, or xmlsec's own version-mismatch error
        return [
            checks.Error(f"SAML sign-in can't load its XML security libraries: {exc}", hint=fix, id="syllabrary.E001")
        ]
    if xmlsec.get_libxml_version() != lxml.etree.LIBXML_VERSION:
        return [
            checks.Error(
                f"lxml uses libxml2 {lxml.etree.LIBXML_VERSION} but xmlsec uses {xmlsec.get_libxml_version()}; "
                "SAML sign-in would fail.",
                hint=fix,
                id="syllabrary.E002",
            )
        ]
    return []


def check_default_database_password(app_configs=None, **kwargs):
    """Warn when a production install still uses the example database password."""
    import os

    from django.conf import settings

    url = os.environ.get("DATABASE_URL", "")
    if settings.DEBUG or ":syllabrary@" not in url:
        return []
    return [
        checks.Warning(
            "The database password is still the example value (syllabrary).",
            hint="Set a long random POSTGRES_PASSWORD and DATABASE_URL before the database is first "
            "created; the syllabrary.sh helper does this for you. See docs/security.md.",
            id="syllabrary.W001",
        )
    ]


def check_https_settings(app_configs=None, **kwargs):
    """Warn when a production install doesn't know it is served over HTTPS.

    Without DJANGO_BEHIND_HTTPS_PROXY or DJANGO_SSL_REDIRECT, sign-in cookies
    are not marked Secure and links Syllabrary builds (LTI, single sign-on)
    start with http://. Fine on a test server; not for real use.
    """
    from django.conf import settings

    if settings.DEBUG or getattr(settings, "DJANGO_BEHIND_HTTPS_PROXY", False) or settings.SECURE_SSL_REDIRECT:
        return []
    return [
        checks.Warning(
            "Debug is off, but neither DJANGO_BEHIND_HTTPS_PROXY nor DJANGO_SSL_REDIRECT is true, so sign-in "
            "cookies can travel over plain HTTP.",
            hint="Serve the site over HTTPS and set DJANGO_BEHIND_HTTPS_PROXY=true (behind Caddy, nginx, IIS or a "
            "load balancer) or DJANGO_SSL_REDIRECT=true. See docs/security.md.",
            id="syllabrary.W002",
        )
    ]


class SyllabraryConfig(AppConfig):
    name = "syllabrary"
    verbose_name = "Syllabrary"

    def ready(self):
        from django.contrib.admin.models import LogEntry

        from . import (
            audit,  # also connects the sign-in / sign-out receivers
            two_factor,  # noqa: F401  (asks for a code after password sign-ins)
        )

        audit.connect_model_signals()
        audit.install_command_hook()

        checks.register(check_saml_libraries)
        checks.register(check_default_database_password)
        checks.register(check_https_settings)
        post_save.connect(_admin_history, sender=LogEntry, dispatch_uid="audit-admin-history")
        # Text shown on many syllabi at once: when it changes, the published
        # syllabi it appears on (in terms that have not ended) get a new
        # version, and the old wording stays in the archive. See versions.py.
        for name in ("SharedSection", "TemplateSection", "Department", "CourseDepartment"):
            model = self.get_model(name)
            pre_save.connect(_shared_text_saving, sender=model, dispatch_uid=f"versions-{name}-presave")
            post_save.connect(_shared_text_changed, sender=model, dispatch_uid=f"versions-{name}-save")
            post_delete.connect(_shared_text_changed, sender=model, dispatch_uid=f"versions-{name}-delete")
