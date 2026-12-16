"""How the Django admin looks: the site's name in the header, and the admin
home page grouped into sections people recognize (Setup, Content, People,
Integrations, Logs) instead of by Python app.

Only the admin's own lists change; every page keeps its address.
"""

from django.contrib import admin
from django.db import DatabaseError
from django.urls import reverse
from django.utils.functional import lazy

# (group name, [(app_label, model object_name, display name or None), ...]) in display order.
GROUPS = [
    (
        "Setup",
        [
            ("syllabrary", "SiteSettings", None),
            ("syllabrary", "SyllabusTemplate", None),
            ("syllabrary", "SharedSection", "Shared syllabus text"),
            ("syllabrary", "College", None),
            ("syllabrary", "Department", None),
            ("syllabrary", "CourseDepartment", None),
        ],
    ),
    (
        "Content",
        [
            ("syllabrary", "Syllabus", None),
            ("syllabrary", "FacultyProfile", None),
            ("syllabrary", "Term", None),
            ("syllabrary", "Course", None),
            ("syllabrary", "Section", None),
        ],
    ),
    (
        "People",
        [
            ("syllabrary", "Instructor", None),
            ("syllabrary", "DirectoryPerson", "Instructor directory"),
            ("auth", "User", None),
            ("auth", "Group", None),
            ("syllabrary", "AccessGrant", None),
            ("syllabrary", "TwoFactorDevice", "Two-factor sign-in"),
            ("socialaccount", "SocialAccount", "Single sign-on links"),
        ],
    ),
    (
        "Integrations",
        [
            ("integrations", "LTIPlatform", "LMS connections"),
            ("integrations", "LTIContextLink", "LMS course links"),
            ("integrations", "LTIUser", "LMS users"),
            ("integrations", "LTIKey", "LMS connection keys"),
            ("syllabrary", "DirectoryRefresh", "Instructor directory refreshes"),
            ("syllabrary", "DepartmentRefresh", "Department table refreshes"),
        ],
    ),
    ("Logs", [("syllabrary", "AuditEvent", None), ("syllabrary", "HealthAlert", None), ("admin", "LogEntry", None)]),
]


def site_header() -> str:
    """'<site title> administration', or a safe default before the database is ready."""
    from .models import SiteSettings

    try:
        site = SiteSettings.objects.filter(pk=1).only("site_title").first()
    except DatabaseError:
        site = None
    title = site.site_title if site else "Syllabrary"
    return f"{title} administration"


def grouped_app_list(original):
    """Wrap AdminSite.get_app_list so the home page and sidebar show GROUPS."""

    def get_app_list(request, app_label=None):
        apps = original(request, app_label)
        if app_label:  # an app's own page keeps Django's list
            return apps
        found = {}
        for app in apps:
            for m in app["models"]:
                found[(app["app_label"], m["object_name"])] = m
        index = reverse("admin:index")
        out = []
        used = set()
        for name, members in GROUPS:
            models = []
            for app_label_, object_name, label in members:
                m = found.get((app_label_, object_name))
                if m is None:
                    continue
                if label:
                    m = {**m, "name": label}
                models.append(m)
                used.add((app_label_, object_name))
            if models:
                slug = name.lower()
                out.append(
                    {
                        "name": name,
                        "app_label": slug,
                        "app_url": f"{index}#group-{slug}",
                        "has_module_perms": True,
                        "models": models,
                    }
                )
        # Anything not listed above keeps its own group, after these.
        for app in apps:
            rest = [m for m in app["models"] if (app["app_label"], m["object_name"]) not in used]
            if rest:
                out.append({**app, "models": rest})
        return out

    return get_app_list


def install(site=admin.site) -> None:
    site.site_header = lazy(site_header, str)()
    site.site_title = lazy(site_header, str)()
    site.index_title = "Manage your syllabus library"
    site.get_app_list = grouped_app_list(site.get_app_list)
