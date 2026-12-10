"""The Connections pages: who may use them, settings changed on the page, run now, CSV upload, the data map."""

import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from integrations.directory.base import column_names
from integrations.models import LTIPlatform
from syllabrary import alerts, connection_settings, connections, datamap, mail, sync_runs
from syllabrary.models import (
    AuditEvent,
    ConnectionSetting,
    DirectoryPerson,
    DirectoryRefresh,
    Instructor,
    ScheduleSyncRun,
    Section,
)
from syllabrary.sync import DescriptionPlanner, default_term_codes

PASSWORD = "x-test-pass-123"
SAMPLE_terms = Path("sample_data/terms.csv").read_bytes()
SAMPLE_sections = Path("sample_data/sections.csv").read_bytes()
DIRECTORY_CSV = "instructor_id,email,sso_id,first_name,last_name\nP1001,riley@example.edu,rexample,Riley,Example\n"


@pytest.fixture
def superuser(db):
    return get_user_model().objects.create_superuser("root", email="root@example.edu", password=PASSWORD)


@pytest.fixture
def root_client(client, superuser):
    client.force_login(superuser)
    return client


def staff_user(username="staff", permission=True):
    user = get_user_model().objects.create_user(
        username, email=f"{username}@example.edu", password=PASSWORD, is_staff=True
    )
    if permission:
        user.user_permissions.add(Permission.objects.get(codename="manage_connections"))
    return user


def page(client, key):
    return client.get(reverse("syllabrary:connection", args=[key]))


# --- Who may use the pages --------------------------------------------------------------


@pytest.mark.django_db
def test_only_superusers_and_permitted_administrators(client):
    url = reverse("syllabrary:connections")
    assert client.get(url).status_code == 302  # to sign in
    client.force_login(staff_user("plain", permission=False))
    assert client.get(url).status_code == 403
    assert client.get(reverse("syllabrary:data_map")).status_code == 403
    assert "Connections</a>" not in client.get(reverse("syllabrary:site_check")).content.decode()
    client.force_login(staff_user("allowed"))
    response = client.get(url)
    assert response.status_code == 200
    assert "Connections</a>" in response.content.decode()


@pytest.mark.django_db
def test_every_connection_page_renders(root_client):
    LTIPlatform.objects.create(
        name="Brightspace",
        issuer="https://lms.example.edu",
        client_id="abc",
        auth_login_url="https://lms.example.edu/auth",
        key_set_url="https://lms.example.edu/jwks",
    )
    home = root_client.get(reverse("syllabrary:connections")).content.decode()
    for key in connections.KEYS:
        assert f'id="connection-{key}"' in home
        response = page(root_client, key)
        assert response.status_code == 200, key
    assert page(root_client, "nope").status_code == 404


# --- Settings changed on the page -------------------------------------------------------------


@pytest.mark.django_db
def test_a_setting_changed_on_the_page_wins_and_is_audited(root_client, settings):
    settings.SIS_SYNC_TERMS = []
    url = reverse("syllabrary:connection", args=["schedule"])
    data = {
        "action": "save",
        "SIS_SYNC_ENABLED": "1",
        "SIS_SYNC_TERMS": "202702\n202708",
        "BANNER_SSB_DELAY": "1.0",
        "SIS_DESCRIPTION_REFRESH_DAYS": "30",
        "SIS_DESCRIPTION_REFRESH_PER_RUN": "50",
    }
    assert root_client.post(url, data).status_code == 302
    assert connection_settings.value("SIS_SYNC_TERMS") == ["202702", "202708"]
    assert default_term_codes(type("A", (), {"complete_export": True})(), ["202702", "202708", "202801"]) == [
        "202702",
        "202708",
    ]
    event = AuditEvent.objects.get(event="connection.setting_changed")
    assert event.username == "root" and event.details["setting"] == "SIS_SYNC_TERMS"
    assert event.details["new"] == "202702, 202708"
    # Only what changed is stored.
    assert list(ConnectionSetting.objects.values_list("name", flat=True)) == ["SIS_SYNC_TERMS"]
    body = page(root_client, "schedule").content.decode()
    assert "Go back to the server setting" in body

    assert root_client.post(url, {"action": "reset", "name": "SIS_SYNC_TERMS"}).status_code == 302
    assert connection_settings.value("SIS_SYNC_TERMS") == []
    assert AuditEvent.objects.filter(event="connection.setting_reset").exists()


@pytest.mark.django_db
def test_bad_values_are_refused(root_client, settings):
    settings.SSO_ENABLED = True
    settings.SSO_ALLOW_ANY_DOMAIN = False
    url = reverse("syllabrary:connection", args=["schedule"])
    response = root_client.post(
        url,
        {
            "action": "save",
            "SIS_SYNC_TERMS": "2027 SP",
            "BANNER_SSB_DELAY": "0.1",
            "SIS_DESCRIPTION_REFRESH_DAYS": "30",
            "SIS_DESCRIPTION_REFRESH_PER_RUN": "50",
        },
    )
    assert response.status_code == 400
    assert not ConnectionSetting.objects.exists()
    sso = connection_settings.current("sso", get_user_model().objects.get(username="root"))
    data = {"action": "save"}
    for c in sso:
        data[c.setting.name] = connection_settings.BY_NAME[c.setting.name].to_form(c.value) or "x"
    data["SSO_ALLOWED_EMAIL_DOMAINS"] = ""
    data["SSO_AUTO_CREATE_USERS"] = "1"
    response = root_client.post(reverse("syllabrary:connection", args=["sso"]), data)
    assert response.status_code == 400
    assert "at least one domain is required" in response.content.decode()
    data["SSO_ALLOWED_EMAIL_DOMAINS"] = "not a domain"
    assert root_client.post(reverse("syllabrary:connection", args=["sso"]), data).status_code == 400
    data["SSO_ALLOWED_EMAIL_DOMAINS"] = "@Example.EDU\nmail.example.edu"
    assert root_client.post(reverse("syllabrary:connection", args=["sso"]), data).status_code == 302
    assert connection_settings.value("SSO_ALLOWED_EMAIL_DOMAINS") == ["example.edu", "mail.example.edu"]


@pytest.mark.django_db
def test_sign_in_settings_need_a_superuser(client):
    user = staff_user()
    client.force_login(user)
    body = page(client, "sso").content.decode()
    assert 'name="SSO_ALLOWED_EMAIL_DOMAINS"' not in body
    assert "Only a superuser can change these" in body
    response = client.post(
        reverse("syllabrary:connection", args=["sso"]),
        {"action": "save", "SSO_BUTTON_LABEL": "Campus sign-in", "SSO_ADMIN_GROUPS": "everyone"},
    )
    assert response.status_code == 302  # only the button label is offered
    assert connection_settings.value("SSO_ADMIN_GROUPS") == []
    assert connection_settings.value("SSO_BUTTON_LABEL") == "Campus sign-in"
    ConnectionSetting.objects.create(name="SSO_ADMIN_GROUPS", value=["staff"])
    response = client.post(
        reverse("syllabrary:connection", args=["sso"]), {"action": "reset", "name": "SSO_ADMIN_GROUPS"}
    )
    assert response.status_code == 403
    # Directory columns that decide sign-in matches are superuser-only too; the rest are not.
    names = {c.setting.name for c in connection_settings.current("directory", user) if c.can_edit}
    assert "INSTRUCTOR_DIRECTORY_COLUMN_ID" not in names and "INSTRUCTOR_DIRECTORY_COLUMN_FIRST_NAME" in names


@pytest.mark.django_db
def test_secrets_are_never_shown(root_client, settings, monkeypatch):
    monkeypatch.setenv("EMAIL_HOST_PASSWORD", "hunter2-secret")
    settings.EMAIL_HOST_PASSWORD = "hunter2-secret"
    monkeypatch.setenv("INSTRUCTOR_DIRECTORY_LOCATION", "https://user:pw@data.example.edu/people.csv?key=abc")
    settings.INSTRUCTOR_DIRECTORY_LOCATION = "https://user:pw@data.example.edu/people.csv?key=abc"
    body = page(root_client, "email").content.decode()
    assert "hunter2" not in body and "EMAIL_HOST_PASSWORD" in body and ">Set<" in body
    body = page(root_client, "directory").content.decode()
    assert "https://data.example.edu/people.csv" in body
    assert "pw@" not in body and "key=abc" not in body
    # Secrets can't be stored even if someone posts them.
    root_client.post(reverse("syllabrary:connection", args=["email"]), {"action": "save", "EMAIL_HOST_PASSWORD": "x"})
    assert not ConnectionSetting.objects.filter(name="EMAIL_HOST_PASSWORD").exists()
    assert not any(
        s.name.endswith(("PASSWORD", "SECRET", "API_KEY", "SP_KEY", "AUTH_HEADER", "DATABASE_URL"))
        for s in connection_settings.EDITABLE
    )


# --- The overrides reach the code that uses them -----------------------------------------------


@pytest.mark.django_db
def test_overrides_reach_the_code(settings):
    settings.ALERT_EMAILS = ["server@example.edu"]
    ConnectionSetting.objects.create(name="ALERT_EMAILS", value=["page@example.edu"])
    assert mail.alert_recipients() == ["page@example.edu"]
    ConnectionSetting.objects.create(name="DEFAULT_FROM_EMAIL", value="Syllabus <noreply@example.edu>")
    assert mail.sender() == "Syllabus <noreply@example.edu>" and mail.sender_set()
    ConnectionSetting.objects.create(name="INSTRUCTOR_DIRECTORY_COLUMN_ID", value="EMPLID")
    assert column_names()["institution_id"] == "EMPLID"
    ConnectionSetting.objects.create(name="SIS_DESCRIPTION_REFRESH_PER_RUN", value=7)
    assert DescriptionPlanner().budget == 7
    ConnectionSetting.objects.create(name="SIS_SYNC_TIME", value="03:30")
    assert sync_runs.sync_time().hour == 3
    ConnectionSetting.objects.create(name="SSO_ATTR_EMAIL", value=["campusMail"])
    assert connection_settings.sso_attributes()["email"] == ["campusMail"]
    assert connection_settings.sso_attributes()["uid"] == settings.SSO_ATTRIBUTES["uid"]


@pytest.mark.django_db
def test_paused_sync_changes_nothing(settings, tmp_path):
    from django.core.management import call_command

    settings.SIS_ADAPTER = "csv"
    settings.SIS_CSV_DIR = "sample_data"
    ConnectionSetting.objects.create(name="SIS_SYNC_ENABLED", value=False)
    call_command("sync_sis", no_directory=True)
    assert not Section.objects.exists() and not ScheduleSyncRun.objects.exists()
    call_command("sync_sis", no_directory=True, force=True, by="root")
    assert Section.objects.exists()
    assert ScheduleSyncRun.objects.get().username == "root"


@pytest.mark.django_db
def test_paused_alerts_email_nobody(settings, mailoutbox):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.EMAIL_HOST = "relay.example.edu"
    settings.ALERT_EMAILS = ["it@example.edu"]
    ConnectionSetting.objects.create(name="HEALTH_ALERTS_ENABLED", value=False)
    problem = connections.sitecheck.Check("backups", "Backups", "fail", "No backup")
    outcome = alerts.process([problem])
    assert outcome.new and not outcome.sent and not mailoutbox


# --- Run now and uploads ---------------------------------------------------------------------


@pytest.mark.django_db
def test_sync_now_from_the_page(root_client, settings):
    settings.SIS_ADAPTER = "csv"
    settings.SIS_CSV_DIR = "sample_data"
    url = reverse("syllabrary:connection", args=["schedule"])
    response = root_client.post(url, {"action": "run", "what": "sync"}, follow=True)
    assert "Synced" in response.content.decode()
    assert Section.objects.exists()
    run = ScheduleSyncRun.objects.get(kind=ScheduleSyncRun.SYNC)
    assert run.username == "root"
    assert AuditEvent.objects.filter(event="connection.run", details__action="sync").exists()


@pytest.mark.django_db
def test_slow_syncs_are_not_offered(root_client, settings):
    settings.SIS_ADAPTER = "banner_ssb"
    settings.BANNER_SSB_SNAPSHOT_DIR = ""
    action = connections.schedule_run_now()
    assert not action.available and "sync_sis" in action.reason
    response = root_client.post(
        reverse("syllabrary:connection", args=["schedule"]), {"action": "run", "what": "sync"}, follow=True
    )
    assert "many minutes" in response.content.decode()
    assert not ScheduleSyncRun.objects.exists()


@pytest.mark.django_db
def test_directory_csv_upload(root_client):
    Instructor.objects.create(external_id="P1001", name="Riley Example")
    url = reverse("syllabrary:connection", args=["directory"])
    upload = SimpleUploadedFile("people.csv", DIRECTORY_CSV.encode(), content_type="text/csv")
    response = root_client.post(url, {"action": "upload_directory", "file": upload}, follow=True)
    assert "Directory uploaded: 1 people read" in response.content.decode()
    person = DirectoryPerson.objects.get()
    assert person.sso_id == "rexample"
    assert Instructor.objects.get().directory_person == person
    refresh = DirectoryRefresh.objects.get()
    assert refresh.source == "upload" and refresh.username == "root"
    assert AuditEvent.objects.filter(event="connection.upload").exists()

    bad = SimpleUploadedFile("people.csv", b"who,what\n1,2\n", content_type="text/csv")
    response = root_client.post(url, {"action": "upload_directory", "file": bad})
    assert response.status_code == 400
    assert "no instructor_id column" in response.content.decode()
    assert DirectoryRefresh.objects.count() == 1


@pytest.mark.django_db
def test_schedule_upload_comes_back_to_the_connection(root_client):
    files = {
        "terms": SimpleUploadedFile("terms.csv", SAMPLE_terms),
        "sections": SimpleUploadedFile("sections.csv", SAMPLE_sections),
    }
    back = reverse("syllabrary:connection", args=["schedule"])
    response = root_client.post(reverse("syllabrary:import_schedule"), {**files, "next": back})
    assert response.status_code == 302 and response["Location"] == back
    response = root_client.post(
        reverse("syllabrary:import_schedule"),
        {
            "terms": SimpleUploadedFile("terms.csv", SAMPLE_terms),
            "sections": SimpleUploadedFile("sections.csv", SAMPLE_sections),
            "next": "https://elsewhere.example.com/",
        },
    )
    assert response["Location"] == reverse("syllabrary:import_schedule")


@pytest.mark.django_db
def test_check_health_now_and_lms_mapping(root_client):
    url = reverse("syllabrary:connection", args=["jobs"])
    response = root_client.post(url, {"action": "run", "what": "check_health"}, follow=True)
    assert "Checked:" in response.content.decode()
    platform = LTIPlatform.objects.create(
        name="Brightspace",
        issuer="https://lms.example.edu",
        client_id="abc",
        auth_login_url="https://lms.example.edu/auth",
        key_set_url="https://lms.example.edu/jwks",
    )
    url = reverse("syllabrary:connection", args=["lms"])
    prefix = f"p{platform.pk}"
    data = {
        "action": "platform",
        "platform": platform.pk,
        f"{prefix}-active": "on",
        f"{prefix}-mapping_source": "context_label",
        f"{prefix}-mapping_pattern": "(?P<crn>\\d{5})",
        f"{prefix}-mapping_term_source": "",
        f"{prefix}-mapping_term": "",
    }
    response = root_client.post(url, data)
    assert response.status_code == 400  # no term group and no term value
    data[f"{prefix}-mapping_term"] = "202702"
    assert root_client.post(url, data).status_code == 302
    platform.refresh_from_db()
    assert platform.mapping_source == "context_label" and platform.mapping_term == "202702"
    assert AuditEvent.objects.filter(event="connection.setting_changed", details__connection="lms").count() == 3


# --- The data map -----------------------------------------------------------------------


@pytest.mark.django_db
def test_data_map_shows_fields_and_follows_settings(root_client, settings):
    settings.SIS_ADAPTER = "csv"
    ConnectionSetting.objects.create(name="INSTRUCTOR_DIRECTORY_COLUMN_EMAIL", value="CAMPUS_EMAIL")
    response = root_client.get(reverse("syllabrary:data_map"))
    body = response.content.decode()
    assert response.status_code == 200
    assert "sections.csv crn" in body and "Section: section ID (CRN)" in body
    assert "column CAMPUS_EMAIL" in body
    assert "<script" not in body.split("<main", 1)[-1].split("</main>")[0]
    # Every link in the picture and the tables goes somewhere real.
    assert 'href="?record=section#fields"' in body
    assert reverse("syllabrary:connection", args=["directory"]) + "#setting-INSTRUCTOR_DIRECTORY_COLUMN_EMAIL" in body

    settings.SIS_ADAPTER = "banner_ssb"
    body = root_client.get(reverse("syllabrary:data_map") + "?record=course").content.decode()
    assert "getCourseDescription" in body and "courseReferenceNumber" not in body
    body = root_client.get(reverse("syllabrary:data_map") + "?connection=sso").content.decode()
    assert "Campus sign-in" in body and "getCourseDescription" not in body

    rows = datamap.rows_for_csv()
    assert rows[0] == ["system", "from", "how", "to", "note", "setting"] and len(rows) > 20
    response = root_client.get(reverse("syllabrary:data_map_csv"))
    assert response["Content-Type"].startswith("text/csv")


@pytest.mark.django_db
def test_every_mapping_points_at_a_real_field():
    for m in datamap.mappings():
        if m.outgoing:
            record, _, field = m.source.partition(".")
            assert field in datamap.RECORDS[record][1]
            continue
        for t in m.targets:
            record, _, field = t.partition(".")
            assert field in datamap.RECORDS[record][1], t
        if m.setting:
            assert m.setting in connection_settings.BY_NAME, m.setting


def test_every_editable_setting_is_a_real_setting():
    from django.conf import settings

    for s in connection_settings.EDITABLE:
        if s.getter is None:
            assert hasattr(settings, s.name), s.name
        assert re.fullmatch(r"[A-Z][A-Z0-9_]+", s.name)


# --- Departments ----------------------------------------------------------------------


@pytest.mark.django_db
def test_department_columns_upload_and_refresh(root_client, settings, tmp_path):
    from integrations.departments.base import column_names as department_columns
    from syllabrary.models import Department, DepartmentRefresh

    url = reverse("syllabrary:connection", args=["departments"])
    response = root_client.post(
        url,
        {
            "action": "save",
            "DEPARTMENT_SOURCE_COLUMN_SUBJECT": "SUBJ_CODE",
            "DEPARTMENT_SOURCE_COLUMN_COURSE_NUMBER": "course_number",
            "DEPARTMENT_SOURCE_COLUMN_DEPARTMENT": "dept_desc",
            "DEPARTMENT_SOURCE_COLUMN_COLLEGE": "college",
            "DEPARTMENT_SOURCE_JSON_KEY": "",
        },
    )
    assert response.status_code == 302
    assert department_columns()["subject"] == "SUBJ_CODE"
    assert AuditEvent.objects.filter(event="connection.setting_changed").exists()

    upload = SimpleUploadedFile("d.csv", b"subj_code,dept_desc,college\nENGL,English,Arts\n", content_type="text/csv")
    response = root_client.post(url, {"action": "upload_departments", "file": upload}, follow=True)
    assert "Read 1 rows" in response.content.decode()
    assert Department.objects.get(name="English").subject_list() == ["ENGL"]
    assert AuditEvent.objects.filter(event="connection.upload").exists()

    # Refresh now: offered for IT's file, never for a live Banner catalog read
    path = tmp_path / "departments.csv"
    path.write_text("subj_code,dept_desc\nHIST,History\n")
    settings.DEPARTMENT_SOURCE, settings.DEPARTMENT_SOURCE_LOCATION = "csv", str(path)
    action = next(a for a in connections.departments().actions if a.key == "refresh_departments")
    assert action.available
    root_client.post(url, {"action": "run", "what": "refresh_departments"})
    assert DepartmentRefresh.objects.first().source == "csv"
    assert Department.objects.filter(name="History").exists()

    settings.DEPARTMENT_SOURCE, settings.SIS_ADAPTER, settings.BANNER_SSB_SNAPSHOT_DIR = "sis", "banner_ssb", ""
    action = next(a for a in connections.departments().actions if a.key == "refresh_departments")
    assert not action.available
    page_text = page(root_client, "departments").content.decode()
    assert "Upload the department table" in page_text
    assert "DEPARTMENT_SOURCE_DATABASE_URL" in page_text
