import zlib

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary.models import FacultyProfile, Instructor, Section, SiteSettings, Syllabus, SyllabusTemplate
from syllabrary.pdfcheck import looks_tagged
from syllabrary.sync import sync
from tests.test_sis import SAMPLE

UNTAGGED = b"%PDF-1.7\n1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj\ntrailer <</Root 1 0 R>>\n%%EOF\n"
TAGGED = (
    b"%PDF-1.7\n1 0 obj <</Type/Catalog/Pages 2 0 R/StructTreeRoot 3 0 R/MarkInfo<</Marked true>>>> endobj\n%%EOF\n"
)
# Catalog inside a compressed object stream, as Word and Acrobat write it.
_obj = zlib.compress(b"1 0 <</Type/Catalog/StructTreeRoot 3 0 R>>")
TAGGED_COMPRESSED = (
    b"%PDF-1.7\n5 0 obj <</Type/ObjStm/Filter/FlateDecode>>\nstream\n" + _obj + b"\nendstream\nendobj\n%%EOF\n"
)


@pytest.fixture
def alex(db):
    sync(CSVAdapter(directory=SAMPLE))
    call_command("load_starter_template")
    user = get_user_model().objects.create_user("alex", password="pw-for-tests-only")
    inst = Instructor.objects.get(external_id="900000001")
    inst.user = user
    inst.save()
    return user


@pytest.fixture
def cvs_on(db):
    site = SiteSettings.load()
    site.faculty_cvs = True
    site.save()
    return site


def _publish_for(user, crn):
    section = Section.objects.get(crn=crn)
    s = Syllabus.objects.create(
        course=section.course,
        term=section.term,
        owner=user,
        template=SyllabusTemplate.default(),
        content={"description": "x"},
    )
    s.sections.set([section])
    s.publish()
    return s


def _save(client, **data):
    payload = {"action": "save", **data}
    return client.post(reverse("syllabrary:my_cv"), payload)


def test_pdf_tag_check():
    assert not looks_tagged(UNTAGGED)
    assert looks_tagged(TAGGED)
    assert looks_tagged(TAGGED_COMPRESSED)


def test_pdf_tag_check_has_limits(monkeypatch):
    """A hostile upload can't make the server inflate without end."""
    from syllabrary import pdfcheck

    bomb = zlib.compress(b"\0" * 3_000_000)
    stream = b"1 0 obj <</Filter/FlateDecode>>\nstream\n" + bomb + b"\nendstream\nendobj\n"
    late = TAGGED_COMPRESSED[len(b"%PDF-1.7\n") :]
    many = b"%PDF-1.7\n" + stream * 12 + late
    seen = []
    real = zlib.decompressobj

    class Counting:
        def __init__(self):
            self.inner = real()

        def decompress(self, data, max_length):
            out = self.inner.decompress(data, max_length)
            seen.append(len(out))
            return out

    monkeypatch.setattr(pdfcheck.zlib, "decompressobj", Counting)
    monkeypatch.setattr(pdfcheck, "MAX_TOTAL_INFLATE", 5_000_000)
    assert not pdfcheck.looks_tagged(many)  # the budget ran out before the tagged stream
    assert sum(seen) <= 5_000_000 + pdfcheck._MAX_INFLATE

    seen.clear()
    monkeypatch.setattr(pdfcheck, "MAX_TOTAL_INFLATE", 20_000_000)
    monkeypatch.setattr(pdfcheck, "MAX_STREAMS", 3)
    assert not pdfcheck.looks_tagged(many) and len(seen) == 3
    # The search stops at the first structure tree.
    seen.clear()
    assert pdfcheck.looks_tagged(TAGGED_COMPRESSED + stream * 5) and len(seen) == 1


def test_cvs_off_by_default(client, alex):
    assert SiteSettings.load().faculty_cvs is False
    client.force_login(alex)
    assert client.get(reverse("syllabrary:my_cv")).status_code == 404
    assert "My CV" not in client.get(reverse("syllabrary:my_syllabi")).content.decode()


def test_instructor_page_lists_published_syllabi_without_contact_details(client, alex):
    s = _publish_for(alex, "20001")
    inst = alex.instructor
    detail = client.get(s.get_absolute_url()).content.decode()
    assert inst.get_absolute_url() in detail  # syllabus links to the instructor page
    html = client.get(inst.get_absolute_url()).content.decode()
    assert "ENGL 1101" in html and s.get_absolute_url() in html
    assert inst.email not in html
    assert inst.external_id not in html


def test_instructor_without_anything_public_is_not_listed(client, alex, cvs_on):
    inst = alex.instructor
    assert client.get(inst.get_absolute_url()).status_code == 404
    FacultyProfile.objects.create(instructor=inst, summary="Private draft", public=False)
    assert client.get(inst.get_absolute_url()).status_code == 404


def test_private_until_faculty_opts_in(client, alex, cvs_on):
    _publish_for(alex, "20001")
    client.force_login(alex)
    _save(client, summary="I teach writing.", education="PhD, English, State University")
    client.logout()
    url = alex.instructor.get_absolute_url()
    assert "I teach writing." not in client.get(url).content.decode()

    client.force_login(alex)
    _save(client, public="on", summary="I teach writing.", education="PhD, English, State University")
    client.logout()
    html = client.get(url).content.decode()
    assert "I teach writing." in html and "PhD, English, State University" in html
    assert alex.instructor.email not in html  # email stays hidden unless chosen


def test_email_only_when_chosen(client, alex, cvs_on):
    client.force_login(alex)
    _save(client, public="on", summary="Bio", show_email="on")
    client.logout()
    assert alex.instructor.email in client.get(alex.instructor.get_absolute_url()).content.decode()


def test_turning_feature_off_hides_cvs(client, alex, cvs_on):
    client.force_login(alex)
    _save(client, public="on", summary="Bio")
    url = alex.instructor.get_absolute_url()
    assert client.get(url).status_code == 200
    cvs_on.faculty_cvs = False
    cvs_on.save()
    assert client.get(url).status_code == 404  # no published syllabi, CV hidden


def test_pdf_upload_requires_accessibility_check_and_is_served(client, alex, cvs_on):
    client.force_login(alex)
    resp = _save(client, public="on", pdf_upload=SimpleUploadedFile("cv.pdf", TAGGED, "application/pdf"))
    assert resp.status_code == 200 and "Confirm you have checked the PDF" in resp.content.decode()
    assert not FacultyProfile.objects.filter(pdf_size__gt=0).exists()

    _save(client, public="on", pdf_accessible="on", pdf_upload=SimpleUploadedFile("cv.pdf", TAGGED, "application/pdf"))
    profile = FacultyProfile.objects.get()
    assert profile.has_pdf() and profile.pdf_tagged is True
    client.logout()
    html = client.get(alex.instructor.get_absolute_url()).content.decode()
    assert "Download CV" in html
    pdf = client.get(reverse("syllabrary:instructor_cv_pdf", args=[alex.instructor.pk]))
    assert pdf["Content-Type"] == "application/pdf" and pdf.content == TAGGED
    assert pdf["X-Content-Type-Options"] == "nosniff"
    # Uploaded files open sandboxed, away from this site's pages and cookies.
    assert pdf["Content-Security-Policy"] == "sandbox"


def test_untagged_pdf_warns(client, alex, cvs_on):
    client.force_login(alex)
    resp = _save(client, pdf_accessible="on", pdf_upload=SimpleUploadedFile("cv.pdf", UNTAGGED, "application/pdf"))
    resp = client.get(resp.url)
    assert "does not appear to have accessibility tags" in resp.content.decode()
    assert FacultyProfile.objects.get().pdf_tagged is False


def test_rejects_non_pdf_and_oversized(client, alex, cvs_on):
    client.force_login(alex)
    resp = _save(
        client,
        pdf_accessible="on",
        pdf_upload=SimpleUploadedFile("cv.pdf", b"<html>not a pdf</html>", "application/pdf"),
    )
    assert "not a PDF" in resp.content.decode()
    cvs_on.cv_pdf_max_mb = 1
    cvs_on.save()
    big = b"%PDF-1.7\n" + b"0" * (1024 * 1024 + 1)
    resp = _save(client, pdf_accessible="on", pdf_upload=SimpleUploadedFile("cv.pdf", big, "application/pdf"))
    assert "larger than 1 MB" in resp.content.decode()
    assert not FacultyProfile.objects.filter(pdf_size__gt=0).exists()


def test_private_pdf_not_served(client, alex, cvs_on):
    client.force_login(alex)
    _save(client, pdf_accessible="on", pdf_upload=SimpleUploadedFile("cv.pdf", TAGGED, "application/pdf"))
    client.logout()
    assert client.get(reverse("syllabrary:instructor_cv_pdf", args=[alex.instructor.pk])).status_code == 404


def test_remove_pdf_and_delete(client, alex, cvs_on):
    client.force_login(alex)
    _save(
        client, summary="Bio", pdf_accessible="on", pdf_upload=SimpleUploadedFile("cv.pdf", TAGGED, "application/pdf")
    )
    _save(client, summary="Bio", remove_pdf="on")
    profile = FacultyProfile.objects.get()
    assert not profile.has_pdf() and profile.pdf is None and profile.summary == "Bio"

    client.post(reverse("syllabrary:my_cv"), {"action": "delete"})  # not confirmed
    assert FacultyProfile.objects.exists()
    client.post(reverse("syllabrary:my_cv"), {"action": "delete", "confirm_delete": "1"})
    assert not FacultyProfile.objects.exists()


def test_unlinked_user_sees_explanation(client, db, cvs_on):
    user = get_user_model().objects.create_user("nobody", password="pw-for-tests-only")
    client.force_login(user)
    assert "isn't linked to an instructor record" in client.get(reverse("syllabrary:my_cv")).content.decode()
