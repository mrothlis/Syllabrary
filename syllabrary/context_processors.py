from django.conf import settings

from .brand import BRAND
from .models import SiteSettings


def _shows_dashboard(request):
    from .compliance import can_view

    return lambda: can_view(request.user)


def _schedule_sync_on(request):
    """Only worked out when the menu asks (staff only), so other pages skip the query."""

    def on():
        from .sync_runs import automatic_sync_on

        return automatic_sync_on()

    return on


def _may_manage(request) -> bool:
    from .connection_settings import may_manage

    user = getattr(request, "user", None)
    return bool(user is not None and may_manage(user))


def _sso_label() -> str:
    from .connection_settings import value

    return value("SSO_BUTTON_LABEL")


def _origin(request) -> str:
    try:
        return f"{request.scheme}://{request.get_host()}"
    except Exception:  # DisallowedHost while rendering an error page
        return ""


def site_settings(request):
    origin = _origin(request)
    return {
        "site_origin": origin,
        "canonical_url": f"{origin}{request.path}" if origin else "",
        "show_dashboard": _shows_dashboard(request),
        "schedule_sync_on": _schedule_sync_on(request),
        "can_manage_connections": lambda: _may_manage(request),
        "branding": SiteSettings.load(),
        "syllabrary_brand": BRAND,
        # development or test, or empty on the production site (no banner).
        "environment_banner": ""
        if settings.SYLLABRARY_ENVIRONMENT == "production"
        else settings.SYLLABRARY_ENVIRONMENT,
        "sso": {
            "enabled": settings.SSO_ENABLED,
            # Read only on pages that show the button (it can be changed on the Connections page).
            "label": _sso_label,
            "protocol": settings.SSO_PROTOCOL,
            "slug": settings.SSO_SLUG,
            "local_login": settings.LOCAL_LOGIN,
        },
    }


# Named "branding", not "site": Django's auth views put their own "site" in the context.
