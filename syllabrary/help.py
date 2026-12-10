"""Faculty help: the "How do I..." questions answered on the help page.

Each topic is an anchor on the help page (templates/syllabrary/help.html).
Faculty pages show a short "How do I..." panel with the topics that fit the
page; the panel links into the help page. Topics that depend on a site
setting (sharing, CVs) are left out when the setting is off.
"""

from .models import SiteSettings

TOPICS = {
    "start": "start a syllabus?",
    "steps": "fill in each step and save?",
    "copy": "copy a syllabus to a new term?",
    "copy-term": "copy all my syllabi into a new term at once?",
    "share": "let a co-instructor or TA work on a syllabus?",
    "publish": "publish my syllabus?",
    "revise": "change a syllabus after it's published?",
    "versions": "see earlier versions?",
    "delete": "delete a draft or throw away changes?",
    "lms": "add my syllabus to my LMS course?",
    "cv": "post my CV?",
    "contact": "get more help?",
}


def hidden_topics(site: SiteSettings) -> set[str]:
    hidden = set()
    if not site.faculty_can_share:
        hidden.add("share")
    if not site.faculty_cvs:
        hidden.add("cv")
    return hidden


def topics(keys: str, site: SiteSettings) -> list[tuple[str, str]]:
    """(anchor, question) for the space-separated topic keys, skipping hidden ones."""
    hidden = hidden_topics(site)
    return [(k, TOPICS[k]) for k in keys.split() if k in TOPICS and k not in hidden]
