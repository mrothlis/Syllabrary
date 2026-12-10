"""Syllabrary's own brand: logo, icons and social card.

Every brand file lives in syllabrary/static/syllabrary/brand/ and is named
only here, so a new design is one folder and this one file. Templates use
these through the ``syllabrary_brand`` context variable (see
context_processors.py). An institution's own logo and favicon, set in Site
settings, are shown instead where they apply.
"""

PROJECT_URL = "https://github.com/mrothlis/syllabrary"

BRAND = {
    "name": "Syllabrary",
    "project_url": PROJECT_URL,
    # Static paths, relative to STATIC_URL.
    "mark": "syllabrary/brand/mark.svg",
    "logo": "syllabrary/brand/logo.svg",
    "favicon_svg": "syllabrary/brand/favicon.svg",
    "favicon_ico": "syllabrary/brand/favicon.ico",
    "apple_touch_icon": "syllabrary/brand/apple-touch-icon.png",
    "social_card": "syllabrary/brand/og-default.png",
}
