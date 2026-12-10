"""SIS_ADAPTER=sql: the schedule read straight from two read-only views."""

import sqlite3
from datetime import date

import pytest
from django.core.exceptions import ImproperlyConfigured

from integrations.sis.base import SISDataError
from integrations.sis.registry import get_adapter
from integrations.sis.sql_adapter import SQLAdapter
from syllabrary.models import Section, Term
from syllabrary.sync import sync


def _campus_db(tmp_path):
    path = tmp_path / "sis.db"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE stvterm (CODE TEXT, DESCR TEXT, STARTS DATE, ENDS DATE);
        INSERT INTO stvterm VALUES ('202702', 'Spring 2027', '2027-01-11', '2027-05-07');
        CREATE VIEW syllabrary_terms AS
            SELECT CODE AS CODE, DESCR AS NAME, STARTS AS START_DATE, ENDS AS END_DATE FROM stvterm;
        CREATE TABLE ssbsect (TERM TEXT, CRN INTEGER, SUBJ TEXT, NUMB TEXT, SEQ TEXT, TITLE TEXT,
                              CREDITS REAL, IDS TEXT, NAMES TEXT, OUTCOMES TEXT);
        INSERT INTO ssbsect VALUES ('202702', 40123, 'hist', '1110', '01', 'World History to 1500', 3.0,
                                    'P1001', 'Riley Example', 'Describe civilizations | Analyze sources');
        INSERT INTO ssbsect VALUES ('202702', 40124, 'HIST', '1110', '02', 'World History to 1500', 3.0,
                                    'P1001;P1002', 'Riley Example;Sam Sample', NULL);
        CREATE VIEW syllabrary_sections AS
            SELECT TERM AS term_code, CRN AS crn, SUBJ AS subject, NUMB AS course_number,
                   SEQ AS section_number, TITLE AS title, CREDITS AS credits, IDS AS instructor_ids,
                   NAMES AS instructor_names, OUTCOMES AS learning_outcomes
            FROM ssbsect;
        """
    )
    con.commit()
    con.close()
    return f"sqlite:///{path}"


@pytest.mark.django_db
def test_reads_both_views(tmp_path):
    adapter = SQLAdapter(url=_campus_db(tmp_path), terms_query="", sections_query="")
    (term,) = adapter.list_terms()
    assert (term.code, term.name, term.start_date, term.end_date) == (
        "202702",
        "Spring 2027",
        date(2027, 1, 11),
        date(2027, 5, 7),
    )
    first, second = adapter.list_sections("202702")
    assert (first.crn, first.subject, first.credits) == ("40123", "HIST", "3")
    assert first.learning_outcomes == "Describe civilizations\nAnalyze sources"
    assert [i.external_id for i in second.instructors] == ["P1001", "P1002"]


@pytest.mark.django_db
def test_sync_saves_the_views(tmp_path):
    adapter = SQLAdapter(url=_campus_db(tmp_path), terms_query="", sections_query="")
    sync(adapter)
    assert Term.objects.get(code="202702").name == "Spring 2027"
    assert Section.objects.filter(term__code="202702").count() == 2


@pytest.mark.django_db
def test_missing_column_is_named(tmp_path):
    url = _campus_db(tmp_path)
    adapter = SQLAdapter(url=url, terms_query="SELECT CODE AS code, DESCR AS name FROM stvterm", sections_query="")
    assert adapter.list_terms()[0].start_date is None
    adapter = SQLAdapter(url=url, terms_query="", sections_query="SELECT TERM AS term_code FROM ssbsect")
    with pytest.raises(SISDataError, match="sections view is missing the column"):
        adapter.list_sections("202702")


@pytest.mark.django_db
def test_only_reads(tmp_path):
    adapter = SQLAdapter(url=_campus_db(tmp_path), terms_query="DELETE FROM stvterm", sections_query="")
    with pytest.raises(SISDataError, match="SIS_TERMS_QUERY must be a SELECT"):
        adapter.list_terms()


def test_registry_and_missing_url(settings):
    settings.SIS_DATABASE_URL = ""
    with pytest.raises(ImproperlyConfigured, match="SIS_DATABASE_URL is empty"):
        get_adapter("sql")
    settings.SIS_DATABASE_URL = "sqlite:///nothing.db"
    assert isinstance(get_adapter("sql"), SQLAdapter)
