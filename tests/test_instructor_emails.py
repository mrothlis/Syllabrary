from io import StringIO

import pytest
from django.core.management import call_command

from integrations.sis.banner_ssb import display_name, person_key
from integrations.sis.base import InstructorRecord, SectionRecord, SISAdapter, TermRecord
from syllabrary.management.commands.import_instructor_emails import name_key
from syllabrary.models import Instructor
from syllabrary.sync import sync


def test_display_name_and_name_key():
    assert display_name("Doe, Riley") == "Riley Doe"
    assert display_name("Riley Doe") == "Riley Doe"
    assert display_name("Fictional, (Drew)Andrew") == "Drew Fictional"
    assert display_name("Placeholder, (Casey)Casey") == "Casey Placeholder"
    assert display_name("Doe, (N.)Nancy Jo") == "N. Jo Doe"
    assert display_name("Doe, ()Riley") == "()Riley Doe"
    assert person_key({"displayName": "Fictional, (Drew)Andrew"}) == "name:(Drew)Andrew Fictional"
    assert name_key("Doe, Riley J.") == name_key("Riley Doe") == "riley doe"
    assert name_key("José Ñúñez") == "jose nunez"


@pytest.fixture
def people(db):
    Instructor.objects.create(external_id="A1", name="Riley Doe")
    Instructor.objects.create(external_id="A2", name="Sam Sample")
    Instructor.objects.create(external_id="A3", name="Sam Sample")
    Instructor.objects.create(external_id="A4", name="Alex Example", email="kept@example.edu")


def run(tmp_path, text, *args):
    p = tmp_path / "emails.csv"
    p.write_text(text)
    out = StringIO()
    call_command("import_instructor_emails", str(p), *args, stdout=out)
    return out.getvalue()


def test_import_matches_by_id_then_unique_name(people, tmp_path):
    out = run(
        tmp_path,
        "external_id,name,email\n"
        ',"Doe, Riley",Riley.Doe@example.edu\n'
        "A3,,sam3@example.edu\n"
        ",Sam Sample,sam@example.edu\n"
        ",Alex Example,new@example.edu\n"
        ",Nobody Here,nobody@example.edu\n"
        ",Bad Email,not-an-email\n",
    )
    assert Instructor.objects.get(external_id="A1").email == "riley.doe@example.edu"
    assert Instructor.objects.get(external_id="A3").email == "sam3@example.edu"
    assert Instructor.objects.get(external_id="A2").email == ""  # ambiguous name, not guessed
    assert Instructor.objects.get(external_id="A4").email == "kept@example.edu"
    assert "Updated 2" in out and "more than one" in out and "Nobody Here" in out and "Bad Email" in out


def test_dry_run_and_overwrite(people, tmp_path):
    run(tmp_path, "name,email\nAlex Example,new@example.edu\n", "--dry-run", "--overwrite")
    assert Instructor.objects.get(external_id="A4").email == "kept@example.edu"
    run(tmp_path, "name,email\nAlex Example,new@example.edu\n", "--overwrite")
    assert Instructor.objects.get(external_id="A4").email == "new@example.edu"


class NoEmailAdapter(SISAdapter):
    name = "noemail"

    def list_terms(self):
        return [TermRecord(code="T1", name="Term")]

    def list_sections(self, term_code):
        return [
            SectionRecord(
                term_code="T1",
                crn="1",
                subject="X",
                course_number="1",
                section_number="1",
                title="X",
                instructors=(InstructorRecord(external_id="A1", name="Riley Doe"),),
            )
        ]


def test_sync_keeps_imported_email(people):
    Instructor.objects.filter(external_id="A1").update(email="riley@example.edu")
    sync(NoEmailAdapter())
    assert Instructor.objects.get(external_id="A1").email == "riley@example.edu"


def test_login_from_name_key(db):
    from syllabrary.accounts import create_login

    i = Instructor.objects.create(external_id="name:Riley Doe", name="Riley Doe")
    username, _ = create_login(i)
    assert username == "riley.doe"


def test_prune_instructors_keeps_teaching_and_linked(people):
    from django.contrib.auth import get_user_model

    from syllabrary.models import Course, Section, Term

    t = Term.objects.create(code="T1", name="T")
    c = Course.objects.create(subject="X", number="1", title="X")
    Section.objects.create(term=t, course=c, crn="1", section_number="1").instructors.add(
        Instructor.objects.get(external_id="A1")
    )
    Instructor.objects.filter(external_id="A2").update(user=get_user_model().objects.create_user("sam"))
    call_command("prune_instructors", stdout=StringIO())
    assert set(Instructor.objects.values_list("external_id", flat=True)) == {"A1", "A2"}
