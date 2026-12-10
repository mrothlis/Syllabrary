from pathlib import Path

import pytest

from integrations.sis.csv_adapter import CSVAdapter
from integrations.sis.registry import get_adapter
from syllabrary.models import Instructor, Section, Term
from syllabrary.sync import sync

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data"


def test_csv_adapter_reads_terms_and_sections():
    a = CSVAdapter(directory=SAMPLE)
    assert [t.code for t in a.list_terms()] == ["202702", "202708"]
    sections = a.list_sections("202702")
    assert len(sections) == 4
    online = a.get_section("202702", "20011")
    assert [i.name for i in online.instructors] == ["Sam Sample", "Jordan Demo"]


def test_registry_resolves_builtins():
    assert get_adapter("csv", directory=SAMPLE).name == "csv"
    with pytest.raises(LookupError):
        get_adapter("nope")


def test_ethos_stub_says_not_implemented():
    from integrations.sis.ethos import EthosAdapter

    with pytest.raises(NotImplementedError):
        EthosAdapter(api_key="k", base_url="https://example.edu").list_terms()


@pytest.mark.django_db
def test_sync_is_idempotent():
    adapter = CSVAdapter(directory=SAMPLE)
    first = sync(adapter)
    second = sync(adapter)
    assert first.sections == second.sections == 5
    assert Term.objects.count() == 2
    assert Section.objects.count() == 5
    assert Instructor.objects.count() == 3


@pytest.mark.django_db
def test_sync_command_explains_a_missing_csv_folder(tmp_path, settings):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    settings.SIS_CSV_DIR = str(tmp_path / "empty")
    with pytest.raises(CommandError, match="terms.csv and sections.csv"):
        call_command("sync_sis", adapter="csv")


@pytest.mark.django_db
def test_sync_command_lists_terms_without_saving(settings):
    from io import StringIO

    from django.core.management import call_command

    settings.SIS_CSV_DIR = str(SAMPLE)
    out = StringIO()
    call_command("sync_sis", adapter="csv", list_terms=True, stdout=out)
    assert "202702" in out.getvalue()
    assert not Term.objects.exists()
