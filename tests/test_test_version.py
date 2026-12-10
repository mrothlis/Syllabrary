import io

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from syllabrary.accounts import create_login
from syllabrary.models import Instructor, Section, Syllabus, Term
from tests.test_sis import SAMPLE


@pytest.mark.django_db
def test_setup_demo_creates_everything_and_is_rerunnable(settings):
    settings.SIS_CSV_DIR = str(SAMPLE)
    out = io.StringIO()
    call_command("setup_demo", admin_password="demo-admin-pass", stdout=out)
    text = out.getvalue()
    assert "admin / demo-admin-pass" in text
    assert Instructor.objects.filter(user__isnull=True).count() == 0
    assert Syllabus.objects.filter(status=Syllabus.Status.PUBLISHED).count() == 1
    call_command("setup_demo", stdout=io.StringIO())  # second run: no duplicates
    assert get_user_model().objects.count() == 4
    assert Syllabus.objects.count() == 1


@pytest.mark.django_db
def test_create_login_uses_email_and_skips_linked(settings):
    settings.SIS_CSV_DIR = str(SAMPLE)
    call_command("sync_sis", stdout=io.StringIO())
    inst = Instructor.objects.get(external_id="900000001")
    username, password = create_login(inst)
    assert username == "alex.example"
    assert get_user_model().objects.get(username=username).check_password(password)
    assert create_login(inst) is None


@pytest.fixture
def staff_client(client, db):
    user = get_user_model().objects.create_user("staff", password="x-test-pass-123", is_staff=True)
    client.force_login(user)
    return client


def _csv(name):
    return SimpleUploadedFile(name, (SAMPLE / name).read_bytes(), content_type="text/csv")


def test_upload_import(staff_client):
    resp = staff_client.post(
        reverse("syllabrary:import_schedule"), {"terms": _csv("terms.csv"), "sections": _csv("sections.csv")}
    )
    assert resp.status_code == 302
    assert Term.objects.count() == 2 and Section.objects.count() == 5


def test_upload_rejects_wrong_columns(staff_client):
    bad = SimpleUploadedFile("terms.csv", b"foo,bar\n1,2\n")
    resp = staff_client.post(reverse("syllabrary:import_schedule"), {"terms": bad, "sections": _csv("sections.csv")})
    assert resp.status_code == 200
    assert "missing column" in resp.content.decode()
    assert not Term.objects.exists()


def test_import_page_is_staff_only(client, db):
    resp = client.get(reverse("syllabrary:import_schedule"))
    assert resp.status_code == 302 and "login" in resp.url


@pytest.mark.django_db
def test_section_link_redirects_once_published(client, settings):
    settings.SIS_CSV_DIR = str(SAMPLE)
    call_command("setup_demo", stdout=io.StringIO())
    published = Syllabus.objects.get().sections.get()
    resp = client.get(reverse("syllabrary:section_link", args=[published.term.code, published.crn]))
    assert resp.status_code == 302 and resp.url == Syllabus.objects.get().get_absolute_url()
    other = Section.objects.exclude(pk=published.pk).first()
    resp = client.get(reverse("syllabrary:section_link", args=[other.term.code, other.crn]))
    assert resp.status_code == 200 and "has not been posted yet" in resp.content.decode()
