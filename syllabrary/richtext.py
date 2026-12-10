"""Formatted text for syllabus sections: a small, safe subset of HTML.

Faculty and administrators can use headings, bold and italic, bulleted and
numbered lists, links and simple tables. Everything else is removed by an
allow-list sanitizer (nh3) when the text is saved, and again when it is shown,
so older content and anything pasted in from a word processor is always safe.

Section titles are level 2 headings on the syllabus page, so headings inside a
section are kept at levels 3 and 4 to keep the outline in order for screen
reader users. Answers written before formatting existed are plain text; they
are turned into paragraphs, so nothing needs migrating.
"""

import html as html_lib
import re

import nh3
from django.utils.html import escape, linebreaks
from django.utils.safestring import SafeString, mark_safe

TAGS = {
    "p",
    "br",
    "h3",
    "h4",
    "strong",
    "em",
    "ul",
    "ol",
    "li",
    "a",
    "blockquote",
    "table",
    "caption",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}
ATTRIBUTES = {
    "a": {"href"},
    "th": {"colspan", "rowspan"},  # scope is allowed by value below
    "td": {"colspan", "rowspan"},
}
URL_SCHEMES = {"http", "https", "mailto"}

_LOOKS_LIKE_HTML = re.compile(r"^\s*<(p|h[1-6]|ul|ol|table|blockquote|div)[\s>]", re.I)
# Tags renamed before sanitizing, so their content keeps its meaning.
_RENAMES = [
    (re.compile(r"<(/?)h[12](?=[\s>])", re.I), r"<\1h3"),
    (re.compile(r"<(/?)h[56](?=[\s>])", re.I), r"<\1h4"),
    (re.compile(r"<(/?)b(?=[\s>])", re.I), r"<\1strong"),
    (re.compile(r"<(/?)i(?=[\s>])", re.I), r"<\1em"),
    (re.compile(r"<(/?)div(?=[\s>])", re.I), r"<\1p"),
]
_EMPTY_BLOCK = re.compile(r"<(p|h3|h4|li|blockquote|ul|ol|strong|em)>(\s|&nbsp;|<br>)*</\1>", re.I)
_TAG = re.compile(r"<[^>]+>")
_TABLE = re.compile(r"<table>(.*?)</table>", re.S)
_CAPTION = re.compile(r"<caption>(.*?)</caption>", re.S)


def looks_like_html(value: str) -> bool:
    return bool(_LOOKS_LIKE_HTML.match(value or ""))


def to_html(value: str) -> str:
    """Plain text becomes paragraphs; formatted text is returned as it is."""
    value = value or ""
    if looks_like_html(value):
        return value
    return linebreaks(escape(value.strip())) if value.strip() else ""


def clean(value: str) -> str:
    """Sanitize formatted text (or convert plain text) for storage."""
    html = to_html(value)
    for pattern, repl in _RENAMES:
        html = pattern.sub(repl, html)
    html = nh3.clean(
        html,
        tags=TAGS,
        clean_content_tags={"script", "style"},
        attributes=ATTRIBUTES,
        url_schemes=URL_SCHEMES,
        link_rel="noopener noreferrer",
        tag_attribute_values={"th": {"scope": {"col", "row"}}},
    )
    previous = None
    while previous != html:  # nested empties, e.g. <li><p></p></li>
        previous, html = html, _EMPTY_BLOCK.sub("", html)
    return html.strip()


def is_blank(value: str) -> bool:
    """True when there is no visible text, e.g. an empty table or '<p><br></p>'."""
    text = _TAG.sub("", value or "").replace("&nbsp;", " ")
    return not text.strip()


def _wrap_table(match: re.Match) -> str:
    caption = _CAPTION.search(match.group(1))
    label = html_lib.unescape(_TAG.sub("", caption.group(1))).strip() if caption else ""
    return (
        f'<div class="table-scroll" role="region" tabindex="0" aria-label="{escape(label or "Table")}">'
        f"{match.group(0)}</div>"
    )


def render(value: str) -> SafeString:
    """HTML ready to show. Wide tables scroll on their own on small screens."""
    html = clean(value)
    return mark_safe(_TABLE.sub(_wrap_table, html))


def render_lines(value: str) -> SafeString:
    """List-style answers (one item per line) as a bulleted list."""
    items = [line.strip() for line in (value or "").splitlines() if line.strip()]
    if not items:
        return mark_safe("")
    return mark_safe("<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>")
