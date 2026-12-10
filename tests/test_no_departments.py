"""Departments are optional: an institution whose SIS can't tell them, and that
never adds any, still gets every page and the whole faculty workflow."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from syllabrary.models import College, Department, Syllabus
from tests.test_access import _fill_required
from tests.test_polish import _start, alex  # noqa: F401  (fixture)


@pytest.mark.django_db
def test_everything_works_with_no_departments(client, alex):  # noqa: F811
    assert not Department.objects.exists() and not College.objects.exists()

    # Faculty: start, fill in and publish a syllabus.
    s = _start(client, alex, ["20001"])
    assert client.get(reverse("syllabrary:edit_step", args=[s.uuid, 1])).status_code == 200
    _fill_required(s)
    client.post(reverse("syllabrary:review", args=[s.uuid]))
    s.refresh_from_db()
    assert s.status == Syllabus.Status.PUBLISHED

    # Public pages.
    client.logout()
    for url in (
        reverse("syllabrary:browse"),
        reverse("syllabrary:detail", args=[s.uuid]),
        reverse("syllabrary:section_link", args=[s.sections.first().term.code, s.sections.first().crn]),
    ):
        assert client.get(url, follow=True).status_code == 200, url

    # Administrators: the dashboard groups by subject instead, and the admin works.
    staff = get_user_model().objects.create_superuser("boss", password="pw-for-tests-only")
    client.force_login(staff)
    page = client.get(reverse("syllabrary:compliance"))
    assert page.status_code == 200 and page.context["group_by"] == "subject"
    csv = client.get(reverse("syllabrary:compliance_csv"))
    assert csv.status_code == 200 and b"ENGL" in csv.content
    for url in (
        reverse("syllabrary:get_started"),
        reverse("syllabrary:my_syllabi"),
        reverse("syllabrary:import_schedule"),
        reverse("admin:index"),
        reverse("admin:syllabrary_department_changelist"),
        reverse("admin:syllabrary_sharedsection_add"),
        reverse("admin:syllabrary_accessgrant_add"),
    ):
        assert client.get(url).status_code == 200, url
