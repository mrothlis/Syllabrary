from django import template

from syllabrary import richtext

register = template.Library()


@register.filter
def nonblank_lines(value: str) -> list[str]:
    """Split a multi-line answer into list items, dropping blank lines."""
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


@register.filter
def website_label(url: str) -> str:
    """A URL without its scheme or trailing slash, as readable link text."""
    url = (url or "").strip()
    for prefix in ("https://", "http://"):
        url = url.removeprefix(prefix)
    return url.removeprefix("www.").rstrip("/")


@register.filter
def rich(value: str):
    """Formatted text, sanitized, ready to show."""
    return richtext.render(value)


@register.filter
def render_for(value: str, template_section):
    """Show value the way its template section's kind is shown."""
    return template_section.render(value)


@register.simple_tag
def safe_static(path: str) -> str:
    """Like {% static %}, but never fails: the error page uses it, and must work even
    when the static files manifest is missing or out of date."""
    from django.conf import settings
    from django.templatetags.static import static

    try:
        return static(path)
    except Exception:
        return f"{settings.STATIC_URL}{path}"


@register.simple_tag
def brand_static(name: str) -> str:
    """The URL of one of Syllabrary's brand files (see syllabrary/brand.py), for pages without a context."""
    from syllabrary.brand import BRAND

    return safe_static(BRAND[name])


@register.simple_tag(takes_context=True)
def help_topics(context, keys: str):
    """The "How do I..." questions for a page's help panel."""
    from syllabrary import help as faculty_help
    from syllabrary.models import SiteSettings

    site = context.get("branding") or SiteSettings.load()
    return faculty_help.topics(keys, site)


@register.simple_tag(takes_context=True)
def site_health(context):
    """The Site check summary for the admin home page: {"counts": ..., "worst": "ok"|"warn"|"fail"}."""
    from syllabrary import sitecheck

    return sitecheck.headline(context.get("request"))
