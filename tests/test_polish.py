"""Faculty, student and administrator polish: branding, error pages, the
Get started checklist, faster publishing, and the public pages."""

import datetime
from io import StringIO

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from integrations.models import LTIPlatform
from integrations.sis.csv_adapter import CSVAdapter
from syllabrary import admin_site, setup_checklist, views
from syllabrary.forms import SiteSettingsForm, sniff_image
from syllabrary.models import (
    AuditEvent,
    FacultyProfile,
    Instructor,
    Section,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
    Term,
)
from syllabrary.sync import sync
from tests.test_sis import SAMPLE

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


@pytest.fixture
def alex(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("alex", password="pw-for-tests-only", first_name="Alex")
    inst = Instructor.objects.get(external_id="900000001")
    inst.user = user
    inst.save()
    return user


@pytest.fixture
def staff(db):
    return get_user_model().objects.create_user("boss", password="pw-for-tests-only", is_staff=True)


def _start(client, user, crns):
    client.force_login(user)
    ids = [Section.objects.get(crn=c).pk for c in crns]
    client.post(reverse("syllabrary:start"), {"sections": ids})
    return Syllabus.objects.latest("pk")


def _fill_required(client, s):
    for n, sec in enumerate(s.template.sections.all(), start=1):
        if sec.required and not sec.locked:
            client.post(reverse("syllabrary:edit_step", args=[s.uuid, n]), {"answer": "Text", "action": "save"})


# --- Branding -------------------------------------------------------------------


def test_pages_carry_brand_icons_meta_and_print_parts(client, db):
    html = client.get(reverse("syllabrary:browse")).content.decode()
    assert '<meta name="color-scheme" content="light">' in html
    assert "syllabrary/brand/favicon.svg" in html and "syllabrary/brand/apple-touch-icon.png" in html
    assert 'property="og:image" content="http://testserver/static/syllabrary/brand/og-default.png"' in html
    assert '<link rel="canonical" href="http://testserver/">' in html
    assert 'href="https://github.com/mrothlis/syllabrary"' in html and "Powered by Syllabrary" in html
    assert "Printed on" in html
    assert ">Sign in<" in html and "Faculty sign in" not in html


def test_institution_favicon_replaces_syllabrary_icons(client, db):
    site = SiteSettings.load()
    site.favicon_url = "https://cdn.example.edu/icon.png"
    site.save()
    html = client.get(reverse("syllabrary:browse")).content.decode()
    assert 'href="https://cdn.example.edu/icon.png"' in html
    assert "brand/favicon.svg" not in html


def test_syllabus_page_social_tags_name_course_and_instructor(client, alex):
    s = _start(client, alex, ["20001"])
    _fill_required(client, s)
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    client.logout()
    html = client.get(s.get_absolute_url()).content.decode()
    assert 'property="og:title" content="ENGL 1101: English Composition I (Spring 2027)"' in html
    assert "taught by Alex Example" in html
    assert "Version 1 · published" in html
    assert reverse("syllabrary:versions", args=[s.uuid]) in html
    assert 'class="button secondary small print-button" data-print' in html


def test_user_menu_holds_password_and_sign_out(client, alex):
    client.force_login(alex)
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "data-user-menu" in html and "Account menu for </span>Alex" in html
    menu = html[html.index("data-user-menu") :]
    assert "Change password" in menu and "Sign out" in menu


def test_login_page_shows_help_contact(client, db):
    html = client.get(reverse("login")).content.decode()
    assert "Forgot your password?" in html and "Contact your system administrator." in html
    assert "powered by Syllabrary" in html
    site = SiteSettings.load()
    site.help_contact = "help@example.edu"
    site.save()
    html = client.get(reverse("login")).content.decode()
    assert '<a href="mailto:help@example.edu">help@example.edu</a>' in html
    site.help_contact = "https://help.example.edu/"
    assert site.help_contact_link == "https://help.example.edu/"
    site.help_contact = "the IT desk"
    assert site.help_contact_link == ""


# --- Logo upload ----------------------------------------------------------------


def _settings_form(files, **data):
    site = SiteSettings.load()
    base = {
        "institution_name": "Example University",
        "site_title": "Syllabus Library",
        "primary_color": "#1D3C6E",
        "cv_pdf_max_mb": 5,
        "logo_alt_text": "Example University logo",
    }
    base.update(data)
    return SiteSettingsForm(base, files, instance=site)


def test_logo_upload_accepts_png_and_serves_it(client, db):
    form = _settings_form({"logo_upload": SimpleUploadedFile("logo.png", PNG, content_type="image/png")})
    assert form.is_valid(), form.errors
    site = form.save()
    assert site.primary_color == "#1d3c6e"
    assert site.logo_image_type == "image/png"
    assert site.logo_src.startswith(reverse("syllabrary:site_logo"))
    resp = client.get(reverse("syllabrary:site_logo"))
    assert resp.status_code == 200 and resp["Content-Type"] == "image/png" and bytes(resp.content) == PNG
    html = client.get(reverse("syllabrary:browse")).content.decode()
    assert f'src="{site.logo_src}" alt="Example University logo"' in html.replace("&amp;", "&")

    form = _settings_form({}, remove_logo="on")
    assert form.is_valid(), form.errors
    form.save()
    assert client.get(reverse("syllabrary:site_logo")).status_code == 404


def test_logo_upload_refuses_svg_and_needs_alt_text(db):
    form = _settings_form({"logo_upload": SimpleUploadedFile("logo.svg", SVG, content_type="image/svg+xml")})
    assert not form.is_valid() and "SVG" in str(form.errors["logo_upload"])
    form = _settings_form(
        {"logo_upload": SimpleUploadedFile("logo.png", PNG, content_type="image/png")}, logo_alt_text=""
    )
    assert not form.is_valid() and "logo_alt_text" in form.errors
    big = SimpleUploadedFile("big.png", PNG + b"\x00" * (1024 * 1024), content_type="image/png")
    assert not _settings_form({"logo_upload": big}).is_valid()


def test_sniff_image_types():
    assert sniff_image(PNG) == "image/png"
    assert sniff_image(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert sniff_image(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert sniff_image(SVG) == "" and sniff_image(b"GIF89a") == ""


def test_admin_settings_page_has_colour_picker_and_upload(client, db):
    admin_user = get_user_model().objects.create_superuser("root", "", "pw-for-tests-only")
    client.force_login(admin_user)
    site = SiteSettings.load()
    url = reverse("admin:syllabrary_sitesettings_change", args=[site.pk])
    html = client.get(url).content.decode()
    assert 'type="color"' in html and "data-contrast-hint" in html and "admin-color.js" in html
    assert 'enctype="multipart/form-data"' in html and "logo_upload" in html
    data = {
        "institution_name": "Example University",
        "site_title": "Syllabus Library",
        "primary_color": "#1d3c6e",
        "cv_pdf_max_mb": 5,
        "logo_alt_text": "Logo",
        "faculty_can_share": "on",
        "section_id_label": "CRN",
        "lms_name": "other",
        "logo_upload": SimpleUploadedFile("logo.png", PNG, content_type="image/png"),
    }
    resp = client.post(url, data)
    assert resp.status_code == 302
    assert AuditEvent.objects.filter(event="site.logo_uploaded").exists()


# --- Django admin ---------------------------------------------------------------


def test_admin_header_follows_site_title_and_groups_models(client, db):
    site = SiteSettings.load()
    site.site_title = "Course Outlines"
    site.save()
    assert str(admin.site.site_header) == "Course Outlines administration"
    admin_user = get_user_model().objects.create_superuser("root", "", "pw-for-tests-only")
    client.force_login(admin_user)
    html = client.get(reverse("admin:index")).content.decode()
    assert "Course Outlines administration" in html and "syllabrary/brand/mark.svg" in html
    for group in ("Setup", "Content", "People", "Integrations", "Logs"):
        assert f">{group}<" in html
    assert "LMS connection keys" in html and "LTI tool keys" not in html


def test_admin_header_is_safe_without_the_table(monkeypatch):
    from django.db import DatabaseError

    def broken(*a, **k):
        raise DatabaseError("no table")

    monkeypatch.setattr(SiteSettings.objects, "filter", broken)
    assert admin_site.site_header() == "Syllabrary administration"


def test_app_page_keeps_djangos_list(client, db):
    admin_user = get_user_model().objects.create_superuser("root", "", "pw-for-tests-only")
    request = RequestFactory().get("/admin/syllabrary/")
    request.user = admin_user
    apps = admin.site.get_app_list(request, "syllabrary")
    assert [a["app_label"] for a in apps] == ["syllabrary"]


# --- Error pages ----------------------------------------------------------------


@override_settings(DEBUG=False)
def test_404_page_is_branded_with_a_search_box(client, db):
    resp = client.get("/no-such-page/")
    html = resp.content.decode()
    assert resp.status_code == 404
    assert "We couldn't find that page" in html and 'name="q"' in html and "site-header" in html


@override_settings(DEBUG=False)
def test_403_page_explains_and_links_back(client, alex):
    client.force_login(alex)
    resp = client.get(reverse("syllabrary:compliance"))
    html = resp.content.decode()
    assert resp.status_code == 403
    assert "department chairs" in html and reverse("syllabrary:my_syllabi") in html


def test_500_page_needs_no_context_or_database():
    from django.views.defaults import server_error

    resp = server_error(RequestFactory().get("/"))
    html = resp.content.decode()
    assert resp.status_code == 500 and "Something went wrong" in html and "brand/mark.svg" in html


# --- Browse ---------------------------------------------------------------------


def test_empty_library_says_nothing_published_yet(client, db):
    html = client.get(reverse("syllabrary:browse")).content.decode()
    assert "No syllabi have been published yet" in html and "No syllabi match" not in html


def test_staff_see_get_started_link_on_empty_library(client, staff):
    client.force_login(staff)
    html = client.get(reverse("syllabrary:browse")).content.decode()
    assert reverse("syllabrary:get_started") in html


def test_browse_defaults_to_current_or_next_term(client, alex):
    for crn in ("20001", "30001"):
        s = _start(client, alex, [crn])
        _fill_required(client, s)
        client.post(reverse("syllabrary:review", args=[s.uuid]))
    client.logout()
    html = client.get(reverse("syllabrary:browse")).content.decode()
    assert "Spring 2027 syllabi" in html and "1 syllabus found" in html
    html = client.get(reverse("syllabrary:browse"), {"term": "all"}).content.decode()
    assert "2 syllabi found" in html
    # A search that names no term looks in every term.
    html = client.get(reverse("syllabrary:browse"), {"q": "ENGL"}).content.decode()
    assert "2 syllabi found" in html
    html = client.get(reverse("syllabrary:browse"), {"q": "zzzz"}).content.decode()
    assert "No syllabi match" in html


def test_default_term_rules(db):
    today = timezone.localdate()
    day = datetime.timedelta(days=1)
    past = Term(code="1", name="Past", start_date=today - 90 * day, end_date=today - 30 * day)
    now = Term(code="2", name="Now", start_date=today - day, end_date=today + day)
    soon = Term(code="3", name="Soon", start_date=today + 30 * day, end_date=today + 90 * day)
    assert views.default_term([past, now, soon]) is now
    assert views.default_term([past, soon]) is soon
    assert views.default_term([past]) is past
    assert views.default_term([Term(code="9"), Term(code="10")]).code == "9"
    assert views.default_term([]) is None


# --- Get started ----------------------------------------------------------------


def test_get_started_checklist_ticks_off_steps(client, staff):
    client.force_login(staff)
    progress = setup_checklist.progress()
    assert progress["done"] == 0 and not progress["complete"]
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "Get started: 0 of 6 setup steps done" in html

    site = SiteSettings.load()
    site.institution_name = "Example University"
    site.save()
    call_command("load_starter_template")
    sync(CSVAdapter(directory=SAMPLE))
    Instructor.objects.filter(external_id="900000001").update(user=staff)
    client.post(reverse("syllabrary:get_started"), {"action": "skip_lms"})
    assert AuditEvent.objects.filter(event="setup.lms_skipped").exists()
    done = {s.key for s in setup_checklist.steps() if s.done}
    assert done == {"site", "template", "schedule", "logins", "lms"} or "policies" in done
    html = client.get(reverse("syllabrary:get_started")).content.decode()
    assert "Show the LMS step again" in html
    client.post(reverse("syllabrary:get_started"), {"action": "unskip_lms"})
    assert not SiteSettings.load().lms_setup_skipped
    LTIPlatform.objects.create(name="LMS", issuer="https://lms.example.edu", client_id="x")
    assert next(s for s in setup_checklist.steps() if s.key == "lms").done


def test_get_started_is_for_staff_only(client, alex):
    client.force_login(alex)
    assert client.get(reverse("syllabrary:get_started")).status_code == 302
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "setup steps done" not in html


def test_staff_without_sections_get_a_clear_empty_message(client, staff):
    client.force_login(staff)
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert "Pick your sections" not in html and "Administrators don't need syllabi" in html


# --- Start a syllabus -----------------------------------------------------------


def test_start_form_groups_by_term_and_explains_errors(client, alex):
    client.force_login(alex)
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert 'class="term-group-title">Fall 2027<' in html and 'class="term-group-title">Spring 2027<' in html
    resp = client.post(reverse("syllabrary:start"), {})
    assert resp.status_code == 400 and "Pick at least one section." in resp.content.decode()


def test_only_section_is_preselected(client, db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("jordan", password="pw-for-tests-only")
    Instructor.objects.filter(external_id="900000003").update(user=user)
    client.force_login(user)
    html = client.get(reverse("syllabrary:my_syllabi")).content.decode()
    assert html.count('name="sections"') == 1 and "checked" in html.split('name="sections"')[1][:120]


# --- Faster publishing ----------------------------------------------------------


def test_progress_leaves_out_locked_sections_and_next_skips_them(client, alex):
    s = _start(client, alex, ["20001"])
    steps = list(s.template.sections.all())
    locked = [n for n, sec in enumerate(steps, start=1) if sec.locked]
    assert locked
    own = len(steps) - len(locked)
    html = client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).content.decode()
    assert f"of {own} sections filled in" in html
    assert 'class="is-locked"' in html and "(added by your institution)" in html
    before = locked[0] - 1
    resp = client.post(reverse("syllabrary:edit_step", args=[s.uuid, before]), {"answer": "x", "action": "next"})
    target = int(resp.url.rstrip("/").split("/")[-1]) if "/step/" in resp.url else None
    assert target is None or not steps[target - 1].locked


def test_skip_to_review_once_required_is_filled(client, alex):
    s = _start(client, alex, ["20001"])
    html = client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).content.decode()
    assert 'value="review"' not in html
    _fill_required(client, s)
    html = client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).content.decode()
    assert 'value="review"' in html and "Everything required is filled in" in html
    resp = client.post(reverse("syllabrary:edit_step", args=[s.uuid, 1]), {"answer": "y", "action": "review"})
    assert resp.url == reverse("syllabrary:review", args=[s.uuid])


def test_review_has_a_publish_bar_at_the_top_and_marks_locked_sections(client, alex):
    s = _start(client, alex, ["20001"])
    _fill_required(client, s)
    html = client.get(reverse("syllabrary:review", args=[s.uuid])).content.decode()
    assert html.index('class="ready-bar"') < html.index('id="publish-form"')
    assert "Added by your institution" in html and "Not provided yet: ask your administrator." in html
    resp = client.post(reverse("syllabrary:review", args=[s.uuid]))
    assert resp.url == f"{reverse('syllabrary:my_syllabi')}?published={s.uuid}#just-published"
    html = client.get(resp.url).content.decode()
    assert 'id="just-published"' in html and "is published" in html
    assert html.count('data-copy="link-') == 1  # the LMS box isn't repeated on the syllabus's own card


def test_new_syllabus_starts_with_instructor_names_only(client, alex):
    s = _start(client, alex, ["20001"])
    text = s.content.get("instructor_info", "")
    assert "Alex Example" in text and "@" not in text


# --- Not posted yet -------------------------------------------------------------


def test_not_posted_page_names_instructor_and_keeps_email_private(client, alex):
    url = reverse("syllabrary:section_link", args=["202702", "20001"])
    html = client.get(url).content.decode()
    assert "Ask your instructor" in html and "Alex Example" in html and "alex.example@example.edu" not in html
    site = SiteSettings.load()
    site.faculty_cvs = True
    site.save()
    FacultyProfile.objects.create(
        instructor=Instructor.objects.get(external_id="900000001"), public=True, show_email=True, title="Professor"
    )
    html = client.get(url).content.decode()
    assert 'href="mailto:alex.example@example.edu"' in html


# --- setup_site -----------------------------------------------------------------


def test_setup_site_sets_institution_name_once(db, monkeypatch):
    monkeypatch.setenv("SYLLABRARY_STARTER_TEMPLATE", "false")
    out = StringIO()
    call_command("setup_site", stdout=out)
    assert "still says" in out.getvalue()
    monkeypatch.setenv("SYLLABRARY_INSTITUTION_NAME", "Example University")
    call_command("setup_site", stdout=StringIO())
    assert SiteSettings.load().institution_name == "Example University"
    call_command("setup_site", institution="Other Name", stdout=StringIO())
    assert SiteSettings.load().institution_name == "Example University"


def test_lti_setup_page_has_copy_buttons(client, staff):
    client.force_login(staff)
    html = client.get(reverse("lti:setup")).content.decode()
    assert 'class="hero hero-light"' in html and html.count("data-copy=") == 7 and "copy-links.js" in html


def test_template_without_editable_steps_goes_to_review(client, alex):
    template = SyllabusTemplate.default()
    template.sections.update(locked=True)
    client.force_login(alex)
    resp = client.post(reverse("syllabrary:start"), {"sections": [Section.objects.get(crn="20001").pk]})
    assert resp.url.endswith("/review/")


# --- Site setting: show instructor emails publicly -------------------------------


def _show_emails():
    site = SiteSettings.load()
    site.show_instructor_emails = True
    site.save()


def test_site_setting_shows_instructor_emails_everywhere(client, alex):
    _show_emails()
    url = reverse("syllabrary:section_link", args=["202702", "20001"])
    assert 'href="mailto:alex.example@example.edu"' in client.get(url).content.decode()

    s = _start(client, alex, ["20001"])
    text = s.content.get("instructor_info", "")
    assert "Alex Example" in text and "alex.example@example.edu" in text

    _fill_required(client, s)
    client.post(reverse("syllabrary:review", args=[s.uuid]), {"action": "publish"})
    s.refresh_from_db()
    detail = client.get(s.get_absolute_url()).content.decode()
    assert 'href="mailto:alex.example@example.edu"' in detail
    inst = Instructor.objects.get(external_id="900000001")
    page = client.get(inst.get_absolute_url()).content.decode()
    assert 'href="mailto:alex.example@example.edu"' in page


def test_instructor_emails_stay_private_by_default(client, alex):
    inst = Instructor.objects.get(external_id="900000001")
    assert inst.public_email() == ""
    _show_emails()
    assert inst.public_email() == "alex.example@example.edu"
    inst.email = ""
    assert inst.public_email() == ""
