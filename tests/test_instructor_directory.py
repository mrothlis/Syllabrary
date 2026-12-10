"""The instructor directory: sources, saving, matching to the schedule, the admin page, and sign-in."""

import io
import json
import sqlite3
import urllib.error
from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse

from integrations.directory import registry
from integrations.directory.base import DirectoryError, DirectoryRow, rows_from_records
from integrations.directory.file_source import CSVSource, JSONSource, fetch
from integrations.directory.sql_source import SQLSource, check_query, database_settings
from syllabrary import directory
from syllabrary.models import AuditEvent, Course, DirectoryPerson, DirectoryRefresh, Instructor, Section, Term
from tests.test_sso import _sign_in, sso_settings

CSV = (
    "instructor_id,email,sso_id,first_name,last_name\n"
    "900100001,riley.doe@example.edu,rdoe,Riley,Doe\n"
    "900100002,sam.park@example.edu,spark,Sam,Park\n"
    "900100003,alex.kim@example.edu,akim,Alex,Kim\n"
)


def write(tmp_path, text, name="instructors.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def csv_settings(tmp_path, text=CSV, **extra):
    return override_settings(
        INSTRUCTOR_DIRECTORY_SOURCE="csv", INSTRUCTOR_DIRECTORY_LOCATION=write(tmp_path, text), **extra
    )


def row(iid, email="", sso="", first="", last="", name=""):
    return DirectoryRow(iid, email, sso, first, last, name)


def teaching(*instructors):
    """Put the instructors on a listed section in a term that hasn't ended."""
    term, _ = Term.objects.get_or_create(code="T1", defaults={"name": "Term", "end_date": date.today() + timedelta(90)})
    course, _ = Course.objects.get_or_create(subject="ENGL", number="1101", defaults={"title": "Comp"})
    section = Section.objects.create(term=term, course=course, crn=str(Section.objects.count() + 1), listed=True)
    section.instructors.set(instructors)
    return section


@pytest.fixture
def staff_client(client, db):
    user = get_user_model().objects.create_user("staff", password="x-test-pass-123", is_staff=True)
    client.force_login(user)
    return client


# --- Reading the table ---------------------------------------------------------------------------


def test_rows_from_records_maps_columns_without_regard_to_case():
    rows = rows_from_records([{"INSTRUCTOR_ID": 900100001.0, "EMAIL": "A@Example.EDU ", "SSO_ID": "a"}], "view")
    assert rows == [DirectoryRow("900100001", "a@example.edu", "a", source_row=1)]


@override_settings(INSTRUCTOR_DIRECTORY_COLUMN_ID="SPRIDEN_ID", INSTRUCTOR_DIRECTORY_COLUMN_SSO_ID="USERNAME")
def test_column_names_come_from_settings():
    rows = rows_from_records([{"spriden_id": "9001", "username": "kdoe"}], "view")
    assert (rows[0].institution_id, rows[0].sso_id) == ("9001", "kdoe")


@pytest.mark.parametrize(
    "records, message",
    [
        ([{"email": "a@example.edu"}], "no instructor_id column"),
        ([{"instructor_id": "1", "phone": "x"}], "neither an email column"),
        ([{"instructor_id": "", "email": "a@example.edu"}], "instructor ID is empty"),
        ([{"instructor_id": "1", "email": "not-an-email"}], "is not an email address"),
        ([{"instructor_id": "1", "email": "a@example.edu", "sso_id": "x" * 300}], "sso_id is too long"),
        (
            [{"instructor_id": "1", "email": "a@example.edu"}, {"instructor_id": "1", "email": "b@example.edu"}],
            "also on row 1",
        ),
    ],
)
def test_bad_rows_are_refused_with_the_row_named(records, message):
    with pytest.raises(DirectoryError, match=message):
        rows_from_records(records, "file")


def test_many_problems_are_summarized():
    records = [{"instructor_id": "", "email": "a@example.edu"}] * 20
    with pytest.raises(DirectoryError, match="and 5 more"):
        rows_from_records(records, "file")


def test_csv_file(tmp_path):
    source = CSVSource(location=write(tmp_path, CSV))
    rows = source.read()
    assert [r.institution_id for r in rows] == ["900100001", "900100002", "900100003"]
    assert rows[0].source_row == 2 and source.describe().startswith("CSV file ")


def test_csv_file_problems(tmp_path):
    with pytest.raises(DirectoryError, match="no directory file"):
        CSVSource(location=str(tmp_path / "missing.csv")).read()
    with pytest.raises(DirectoryError, match="no header row"):
        CSVSource(location=write(tmp_path, "")).read()
    with pytest.raises(DirectoryError, match="no instructor_id column"):
        CSVSource(location=write(tmp_path, "id,email\n")).read()
    path = tmp_path / "latin1.csv"
    path.write_bytes("instructor_id,email\n1,jos\xe9@example.edu\n".encode("latin-1"))
    with pytest.raises(DirectoryError, match="not UTF-8"):
        CSVSource(location=str(path)).read()
    with pytest.raises(DirectoryError, match="LOCATION is empty"):
        CSVSource(location="")
    assert CSVSource(location=write(tmp_path, "instructor_id,email\n")).read() == []


def test_json_source(tmp_path):
    body = {"data": {"people": [{"instructor_id": "1", "email": "a@example.edu"}]}}
    rows = JSONSource(location=write(tmp_path, json.dumps(body), "d.json"), json_key="data.people").read()
    assert rows[0].email == "a@example.edu"
    with pytest.raises(DirectoryError, match="no 'items' key"):
        JSONSource(location=write(tmp_path, json.dumps(body), "d.json"), json_key="items").read()
    with pytest.raises(DirectoryError, match="list of objects"):
        JSONSource(location=write(tmp_path, json.dumps(body), "d.json"), json_key="").read()
    with pytest.raises(DirectoryError, match="not valid JSON"):
        JSONSource(location=write(tmp_path, "{", "d.json"), json_key="").read()


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.requests = body, error, []

    def open(self, request, timeout=None):
        self.requests.append(request)
        if self.error:
            raise self.error
        return FakeResponse(self.body)


def test_https_address_with_a_key():
    opener = FakeOpener(CSV.encode())
    source = CSVSource(
        location="https://user:pw@data.example.edu/directory.csv?key=1", auth_header="Bearer t", opener=opener
    )
    assert len(source.read()) == 3
    assert opener.requests[0].get_header("Authorization") == "Bearer t"
    # The description never shows the password or the query.
    assert source.describe() == "CSV from https://data.example.edu/directory.csv"


def test_address_problems():
    with pytest.raises(DirectoryError, match="must start with https"):
        fetch("http://data.example.edu/d.csv")
    assert fetch("http://localhost/d.csv", opener=FakeOpener(b"x")) == b"x"
    denied = urllib.error.HTTPError("https://x", 401, "Unauthorized", {}, None)
    with pytest.raises(DirectoryError, match="401 Unauthorized. Check INSTRUCTOR_DIRECTORY_AUTH_HEADER"):
        fetch("https://x/d.csv", opener=FakeOpener(error=denied))
    with pytest.raises(DirectoryError, match="Could not reach"):
        fetch("https://x/d.csv", opener=FakeOpener(error=urllib.error.URLError("no route")))


def make_view(tmp_path, rows):
    path = tmp_path / "campus.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE people (ID TEXT, EMAIL TEXT, USERNAME TEXT, FIRST TEXT, LAST TEXT)")
    con.execute(
        "CREATE VIEW syllabrary_instructor_directory AS SELECT ID AS instructor_id, EMAIL AS email, "
        "USERNAME AS sso_id, FIRST AS first_name, LAST AS last_name FROM people"
    )
    con.executemany("INSERT INTO people VALUES (?, ?, ?, ?, ?)", rows)
    con.commit()
    con.close()
    return f"sqlite:///{path}"


@pytest.mark.django_db
def test_sql_view(tmp_path):
    url = make_view(tmp_path, [("900100001", "riley.doe@example.edu", "rdoe", "Riley", "Doe")])
    source = SQLSource(url=url, query="")
    rows = source.read()
    assert rows == [DirectoryRow("900100001", "riley.doe@example.edu", "rdoe", "Riley", "Doe", source_row=1)]
    assert "sqlite3 database view" in source.describe()
    # An empty view still has its columns checked.
    empty = tmp_path / "empty"
    empty.mkdir()
    assert SQLSource(url=make_view(empty, []), query="").read() == []
    with pytest.raises(DirectoryError, match="no instructor_id column"):
        SQLSource(url=url, query="SELECT email FROM syllabrary_instructor_directory").read()
    with pytest.raises(DirectoryError, match="refused the query"):
        SQLSource(url=url, query="SELECT * FROM missing_view").read()


def test_sql_query_must_only_read():
    assert check_query(" select * from v; ") == "select * from v"
    assert check_query("WITH x AS (SELECT 1) SELECT * FROM x WHERE a = 'a;b'")
    with pytest.raises(DirectoryError, match="must be a SELECT"):
        check_query("DELETE FROM people")
    with pytest.raises(DirectoryError, match="single SELECT"):
        check_query("SELECT 1; DROP TABLE people")


def test_database_addresses():
    oracle = database_settings("oracle://ro:pw@db.example.edu:1521/PROD")
    assert oracle["ENGINE"] == "django.db.backends.oracle" and oracle["NAME"] == "db.example.edu:1521/PROD"
    assert oracle["HOST"] == ""
    assert database_settings("mssql://ro:pw@db:1433/dir")["ENGINE"] == "mssql"
    with pytest.raises(DirectoryError, match="not a database address") as exc:
        database_settings("nosuch://ro:secretpw@db/x")
    assert "secretpw" not in str(exc.value)
    with pytest.raises(DirectoryError, match="DATABASE_URL is empty"):
        SQLSource(url="")


def test_registry():
    with override_settings(INSTRUCTOR_DIRECTORY_SOURCE=""):
        assert not registry.configured()
        with pytest.raises(DirectoryError, match="No instructor directory"):
            registry.get_source()
    with pytest.raises(DirectoryError, match="planned, not usable yet"):
        registry.get_source("ethos")
    with pytest.raises(DirectoryError, match="Unknown INSTRUCTOR_DIRECTORY_SOURCE 'ldap'"):
        registry.get_source("ldap")
    assert isinstance(registry.get_source("json", location="/x.json"), JSONSource)


# --- Saving it -----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_save_rows_adds_changes_and_retires_people():
    first = directory.save_rows([row(str(n), f"p{n}@example.edu") for n in range(10)])
    assert (first.added, first.changed, first.deactivated) == (10, 0, 0)
    second = directory.save_rows([row(str(n), f"p{n}@example.edu") for n in range(1, 10)])
    assert second.deactivated == 1 and not DirectoryPerson.objects.get(institution_id="0").active
    third = directory.save_rows([row(str(n), "x@example.edu" if n == 2 else f"p{n}@example.edu") for n in range(10)])
    assert third.changed == 2  # person 2's email, and person 0 is back
    assert {c["what"] for c in third.changes} == {"email", "back"}


@pytest.mark.django_db
def test_a_table_that_lost_most_people_is_not_trusted():
    directory.save_rows([row(str(n), f"p{n}@example.edu") for n in range(20)])
    held = directory.save_rows([row("1", "p1@example.edu")])
    assert held.held_back == 19 and held.deactivated == 0 and "sync_directory --allow-drop" in held.warnings[0]
    empty = directory.save_rows([])
    assert empty.held_back == 20 and "has no rows" in empty.warnings[0]
    allowed = directory.save_rows([row("1", "p1@example.edu")], allow_drop=True)
    assert allowed.deactivated == 19


# --- Matching it to the schedule ------------------------------------------------------------------


@pytest.mark.django_db
def test_matching_by_id_email_and_name():
    directory.save_rows(
        [
            row("900100001", "riley.doe@example.edu", first="Riley", last="Doe"),
            row("900100002", "sam.park@example.edu", first="Sam", last="Park"),
            row("900100003", "alex.kim@example.edu", first="Alex", last="Kim"),
            row("900100004", "jo.lane@example.edu", name="Jo Lane"),
        ]
    )
    by_id = Instructor.objects.create(external_id="900100001", name="Riley Doe")
    by_key = Instructor.objects.create(external_id="sam.park@example.edu", name="Sam Park")  # Banner class search
    by_email = Instructor.objects.create(external_id="name:Jo Lane", name="Jo Lane", email="JO.LANE@example.edu")
    by_name = Instructor.objects.create(external_id="name:Alex Kim", name="Kim, Alex J.")
    nobody = Instructor.objects.create(external_id="name:Lee Wu", name="Lee Wu")
    result = directory.link_all()
    for inst, iid, how in [
        (by_id, "900100001", "id"),
        (by_key, "900100002", "email"),
        (by_email, "900100004", "email"),
        (by_name, "900100003", "name"),
    ]:
        inst.refresh_from_db()
        assert (inst.directory_person.institution_id, inst.directory_link) == (iid, how)
    by_id.refresh_from_db()
    assert by_id.email == "riley.doe@example.edu"  # copied from the directory
    assert (result.linked, result.unmatched, result.ambiguous) == (4, 1, 0)
    assert result.emails_updated == 3  # Jo Lane's differs only in letter case
    nobody.refresh_from_db()
    assert nobody.directory_person is None
    # A second run changes nothing.
    again = directory.link_all()
    assert (again.linked, again.emails_updated) == (0, 0), again.changes


@pytest.mark.django_db
def test_doubtful_name_matches_are_left_for_an_administrator():
    directory.save_rows(
        [
            row("1", "pat.one@example.edu", first="Pat", last="Lee"),
            row("2", "pat.two@example.edu", first="Pat", last="Lee"),
            row("3", "chris.ray@example.edu", first="Chris", last="Ray"),
            row("4", "dana.fox@example.edu", first="Dana", last="Fox"),
        ]
    )
    two_rows = Instructor.objects.create(external_id="name:Pat Lee", name="Pat Lee")
    other_email = Instructor.objects.create(external_id="name:Chris Ray", name="Chris Ray", email="cr@elsewhere.edu")
    Instructor.objects.create(external_id="name:Dana Fox", name="Dana Fox")
    Instructor.objects.create(external_id="name:Dana Fox 2", name="Dana  Fox")
    index = directory.Index()
    assert index.match(two_rows).ambiguous and "2 directory rows have the name" in index.match(two_rows).reason
    assert "different email" in index.match(other_email).reason
    result = directory.link_all()
    assert result.linked == 0 and result.ambiguous == 4 and result.unmatched == 0


@pytest.mark.django_db
def test_two_schedule_records_for_one_person():
    """Banner class search can list a person by email in one term and by name in another."""
    directory.save_rows([row("1", "pat.lee@example.edu", first="Pat", last="Lee")])
    Instructor.objects.create(external_id="pat.lee@example.edu", name="Pat Lee")
    by_name = Instructor.objects.create(external_id="name:Pat Lee", name="Pat Lee")
    assert directory.link_all().linked == 2
    by_name.refresh_from_db()
    assert by_name.directory_link == "name"


@pytest.mark.django_db
@override_settings(INSTRUCTOR_DIRECTORY_MATCH_BY_NAME=False, INSTRUCTOR_DIRECTORY_UPDATE_EMAILS=False)
def test_name_matching_and_email_copying_can_be_turned_off():
    directory.save_rows([row("1", "pat.lee@example.edu", first="Pat", last="Lee"), row("2", "b@example.edu")])
    inst = Instructor.objects.create(external_id="name:Pat Lee", name="Pat Lee")
    by_id = Instructor.objects.create(external_id="2", name="B", email="old@example.edu")
    assert "matching by name is off" in directory.Index().match(inst).reason
    directory.link_all()
    by_id.refresh_from_db()
    assert by_id.directory_link == "id" and by_id.email == "old@example.edu"


@pytest.mark.django_db
def test_administrator_decisions_survive_refreshes():
    directory.save_rows([row("1", "a@example.edu", first="Ann", last="Ash"), row("2", "b@example.edu")])
    inst = Instructor.objects.create(external_id="name:Ann Ash", name="Ann Ash")
    guest = Instructor.objects.create(external_id="name:Guest", name="Guest Speaker")
    directory.link_by_hand(inst, DirectoryPerson.objects.get(institution_id="2"))
    directory.mark_not_in_directory(guest)
    directory.link_all()
    inst.refresh_from_db()
    guest.refresh_from_db()
    assert (inst.directory_person.institution_id, inst.directory_link, inst.email) == ("2", "manual", "b@example.edu")
    assert guest.directory_link == "none"
    directory.allow_automatic(inst)
    inst.refresh_from_db()
    # The email copied from the row the administrator chose now matches that row.
    assert (inst.directory_person.institution_id, inst.directory_link) == ("2", "email")
    events = set(AuditEvent.objects.values_list("event", flat=True))
    assert {"directory.matched_by_hand", "directory.marked_not_listed", "directory.match_reset"} <= events


@pytest.mark.django_db
def test_a_match_to_someone_who_left_is_dropped():
    directory.save_rows([row("1", "a@example.edu", first="Ann", last="Ash")])
    inst = Instructor.objects.create(external_id="name:Ann Ash", name="Ann Ash")
    directory.link_all()
    directory.save_rows([], allow_drop=True)
    directory.link_all()
    inst.refresh_from_db()
    assert inst.directory_person is None and inst.directory_link == ""


# --- A refresh, the commands and the pages --------------------------------------------------------


@pytest.mark.django_db
def test_refresh_records_the_run_and_audits_it(tmp_path):
    inst = Instructor.objects.create(external_id="900100002", name="Sam Park")
    with csv_settings(tmp_path):
        run = directory.refresh()
    assert (run.status, run.rows, run.added, run.linked) == ("ok", 3, 3, 1)
    inst.refresh_from_db()
    assert inst.email == "sam.park@example.edu"
    event = AuditEvent.objects.filter(event="directory.refreshed").get()
    assert event.details["rows"] == "3" and event.details["matched"] == "1"


@pytest.mark.django_db
def test_a_failed_read_still_matches_with_the_saved_rows(tmp_path):
    directory.save_rows([row("1", "a@example.edu")])
    Instructor.objects.create(external_id="1", name="A")
    with override_settings(INSTRUCTOR_DIRECTORY_SOURCE="csv", INSTRUCTOR_DIRECTORY_LOCATION=str(tmp_path / "gone.csv")):
        run = directory.refresh()
    assert run.status == "failed" and "no directory file" in run.error and run.linked == 1


@pytest.mark.django_db
def test_old_runs_are_pruned():
    DirectoryRefresh.objects.bulk_create([DirectoryRefresh(status="ok") for _ in range(DirectoryRefresh.KEEP + 5)])
    directory.finish(DirectoryRefresh.objects.create(), directory.Result())
    assert DirectoryRefresh.objects.count() == DirectoryRefresh.KEEP


@pytest.mark.django_db
def test_sync_directory_command(tmp_path):
    with (
        override_settings(INSTRUCTOR_DIRECTORY_SOURCE=""),
        pytest.raises(CommandError, match="No instructor directory"),
    ):
        call_command("sync_directory")
    out = io.StringIO()
    with csv_settings(tmp_path):
        call_command("sync_directory", "--check", stdout=out)
        assert "Read 3 people" in out.getvalue() and "Nothing was saved" in out.getvalue()
        assert DirectoryPerson.objects.count() == 0
        call_command("sync_directory", stdout=out)
    assert "read 3 people (3 new" in out.getvalue() and DirectoryPerson.objects.count() == 3
    with csv_settings(tmp_path, "instructor_id,email\n"):
        err = io.StringIO()
        call_command("sync_directory", stdout=out, stderr=err)
        assert "nobody was marked as having left" in err.getvalue()
        call_command("sync_directory", "--allow-drop", stdout=out)
    assert DirectoryPerson.objects.filter(active=True).count() == 0
    with csv_settings(tmp_path, "id,email\n"):
        with pytest.raises(CommandError, match="no instructor_id column"):
            call_command("sync_directory", "--check")
        with pytest.raises(CommandError, match="no instructor_id column"):
            call_command("sync_directory", stdout=out, stderr=io.StringIO())


SECTIONS = "term_code,crn,subject,course_number,section_number,title,instructor_ids,instructor_names\n"


@pytest.mark.django_db
def test_sync_sis_refreshes_the_directory_afterwards(tmp_path):
    (tmp_path / "terms.csv").write_text("code,name\nT1,Term One\n")
    (tmp_path / "sections.csv").write_text(SECTIONS + "T1,10001,ENGL,1101,01,Comp,900100001,Riley Doe\n")
    out, err = io.StringIO(), io.StringIO()
    with csv_settings(tmp_path, SIS_ADAPTER="csv", SIS_CSV_DIR=str(tmp_path)):
        call_command("sync_sis", stdout=out, stderr=err)
        assert "Instructor directory: read 3 people" in out.getvalue()
        assert Instructor.objects.get(external_id="900100001").directory_link == "id"
        call_command("sync_sis", "--no-directory", stdout=out)
    assert DirectoryRefresh.objects.count() == 1
    # A directory that can't be read makes the sync end with an error, after the schedule is saved.
    with override_settings(
        INSTRUCTOR_DIRECTORY_SOURCE="csv",
        INSTRUCTOR_DIRECTORY_LOCATION=str(tmp_path / "gone.csv"),
        SIS_ADAPTER="csv",
        SIS_CSV_DIR=str(tmp_path),
    ):
        with pytest.raises(CommandError, match="Instructor directory: There is no directory file"):
            call_command("sync_sis", stdout=out, stderr=err)
        # A schedule that fails still lets the directory refresh, and its own error wins.
        (tmp_path / "sections.csv").unlink()
        with pytest.raises(CommandError, match="Can't find the schedule file"):
            call_command("sync_sis", stdout=out, stderr=err)
    assert DirectoryRefresh.objects.count() == 3


@pytest.mark.django_db
def test_directory_page_when_not_set_up(staff_client):
    with override_settings(INSTRUCTOR_DIRECTORY_SOURCE=""):
        html = staff_client.get(reverse("syllabrary:instructor_directory")).content.decode()
        assert "Not set up" in html and "Setting it up" in html and "Refresh now" not in html
        resp = staff_client.post(reverse("syllabrary:instructor_directory"), {"action": "refresh"}, follow=True)
        assert "No instructor directory is set up yet" in resp.content.decode()


@pytest.mark.django_db
def test_directory_page_review_and_actions(staff_client, tmp_path):
    url = reverse("syllabrary:instructor_directory")
    pat = Instructor.objects.create(external_id="name:Pat Lee", name="Pat Lee")
    alex = Instructor.objects.create(external_id="name:Alex Kim", name="Alex Kim")
    stranger = Instructor.objects.create(external_id="name:Lee Wu", name="Lee Wu")
    teaching(pat, alex, stranger)
    with csv_settings(
        tmp_path, CSV + "900100004,pat.a@example.edu,pa,Pat,Lee\n900100005,pat.b@example.edu,pb,Pat,Lee\n"
    ):
        resp = staff_client.post(url, {"action": "refresh"}, follow=True)
        html = resp.content.decode()
        assert "Directory refreshed: 5 people read, 1 more instructors matched" in html
        assert "Instructors to match (2)" in html and "2 directory rows have the name Pat Lee" in html
        assert "Matched by name: please check (1)" in html and "Alex Kim" in html
        # Pick one of the two rows.
        staff_client.post(url, {"action": "match", "instructor": pat.pk, "institution_id": "900100005"})
        pat.refresh_from_db()
        assert (pat.directory_person.institution_id, pat.directory_link) == ("900100005", "manual")
        # A mistyped ID changes nothing.
        resp = staff_client.post(
            url, {"action": "match", "instructor": stranger.pk, "institution_id": "123"}, follow=True
        )
        assert "No one in the directory has the instructor ID 123" in resp.content.decode()
        staff_client.post(url, {"action": "not_listed", "instructor": stranger.pk})
        staff_client.post(url, {"action": "confirm", "instructor": alex.pk})
        alex.refresh_from_db()
        assert alex.directory_link == "manual"
        html = staff_client.get(url).content.decode()
        assert "Instructors to match (0)" in html and "Marked as not in the directory (1)" in html
        staff_client.post(url, {"action": "reset", "instructor": stranger.pk})
        stranger.refresh_from_db()
        assert stranger.directory_link == ""
        assert staff_client.post(url, {"action": "bogus", "instructor": stranger.pk}).status_code == 404
        assert staff_client.post(url, {"action": "confirm", "instructor": stranger.pk}).status_code == 404
    # The status box shows on the Schedule sync page too.
    with csv_settings(tmp_path, SIS_ADAPTER="banner_ssb"):
        html = staff_client.get(reverse("syllabrary:schedule_sync")).content.decode()
        assert 'id="directory-heading"' in html and "people in the directory" in html


@pytest.mark.django_db
def test_failed_refresh_from_the_page(staff_client, tmp_path):
    with override_settings(INSTRUCTOR_DIRECTORY_SOURCE="sql", INSTRUCTOR_DIRECTORY_DATABASE_URL=""):
        resp = staff_client.post(reverse("syllabrary:instructor_directory"), {"action": "refresh"}, follow=True)
        html = resp.content.decode()
        assert "The directory could not be read" in html and "Setting problem" in html


@pytest.mark.django_db
def test_directory_page_is_for_administrators(client):
    user = get_user_model().objects.create_user("prof", password="x-test-pass-123")
    client.force_login(user)
    assert client.get(reverse("syllabrary:instructor_directory")).status_code == 302


@pytest.mark.django_db
def test_admin_lists_are_read_only(admin_client):
    directory.save_rows([row("1", "a@example.edu")])
    assert admin_client.get(reverse("admin:syllabrary_directoryperson_changelist")).status_code == 200
    assert admin_client.get(reverse("admin:syllabrary_directoryperson_add")).status_code == 403
    assert admin_client.get(reverse("admin:syllabrary_directoryrefresh_changelist")).status_code == 200


# --- Campus sign-in ------------------------------------------------------------------------------


@pytest.mark.django_db
@sso_settings()
def test_sign_in_finds_the_instructor_through_the_sign_in_id():
    """The schedule has no email for this instructor; the directory says which sign-in is theirs."""
    directory.save_rows([row("900100001", "rdoe@example.edu", sso="sub-rdoe", first="Riley", last="Doe")])
    inst = Instructor.objects.create(external_id="name:Riley Doe", name="Riley Doe")
    directory.link_all()
    login = _sign_in({"email": "riley.preferred@example.edu"}, uid="sub-rdoe")
    inst.refresh_from_db()
    assert inst.user == login.user


@pytest.mark.django_db
@sso_settings(INSTRUCTOR_DIRECTORY_SSO_VALUE="employee_id")
def test_sign_in_by_employee_id_through_the_directory():
    directory.save_rows([row("900100001", "", sso="900100001")])
    inst = Instructor.objects.create(external_id="900100001", name="Riley Doe")
    directory.link_all()
    login = _sign_in({"email": "someone@example.edu", "employee_id": "900100001"})
    inst.refresh_from_db()
    assert inst.user == login.user


@pytest.mark.django_db
@sso_settings(INSTRUCTOR_DIRECTORY_SSO_VALUE="netid")
def test_sign_in_by_any_attribute():
    directory.save_rows([row("1", "x@example.edu", sso="rdoe")])
    inst = Instructor.objects.create(external_id="1", name="Riley Doe")
    directory.link_all()
    login = _sign_in({"email": "elsewhere@example.edu", "netid": "RDOE"})
    inst.refresh_from_db()
    assert inst.user == login.user


@pytest.mark.django_db
@sso_settings(INSTRUCTOR_DIRECTORY_SSO_VALUE="email")
def test_directory_people_who_left_or_are_ambiguous_are_not_used():
    directory.save_rows(
        [row("1", "a@example.edu", sso="a@example.edu"), row("2", "b@example.edu", sso="a@example.edu")]
    )
    assert directory.person_for_sign_in("a@example.edu") is None  # two rows: no guess
    assert directory.person_for_sign_in("", "", "a@example.edu").institution_id == "1"
    assert directory.instructor_for_sign_in("zzz") is None
    Instructor.objects.create(external_id="2", name="B", directory_link="none")
    assert directory.instructor_for_sign_in("", "2") is None
