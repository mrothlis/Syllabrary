"""Run from the Syllabrary folder: python -m pytest examples/sis_adapter_example/tests"""

from pathlib import Path

import pytest
from syllabrary_sis_example.adapter import ExampleAdapter, ExampleSISError

from syllabrary.models import Section, Term
from syllabrary.sync import sync

SAMPLE = Path(__file__).resolve().parent.parent / "sample.json"


def test_records():
    adapter = ExampleAdapter(path=str(SAMPLE))
    assert [t.code for t in adapter.list_terms()] == ["2027SP"]
    (section,) = adapter.list_sections("2027SP")
    assert section.subject == "HIST" and section.crn == "40123"
    assert section.learning_outcomes == "Describe major civilizations.\nAnalyze primary sources."


def test_missing_setting_has_a_clear_message(monkeypatch):
    monkeypatch.delenv("EXAMPLE_SIS_FILE", raising=False)
    with pytest.raises(ExampleSISError, match="EXAMPLE_SIS_FILE"):
        ExampleAdapter()


@pytest.mark.django_db
def test_sync_saves_the_schedule():
    sync(ExampleAdapter(path=str(SAMPLE)))
    assert Term.objects.get().code == "2027SP"
    assert Section.objects.get().course.title == "World History to 1500"
