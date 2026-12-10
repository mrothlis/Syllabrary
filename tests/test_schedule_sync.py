"""The Schedule sync page: each sync, download and upload is recorded and shown."""

import http.client
import io
import shutil
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone

from integrations.sis.banner_ssb import BannerSSBAdapter
from syllabrary import setup_checklist, sync_runs
from syllabrary.models import AuditEvent, ScheduleSyncRun
from syllabrary.sync import sync
from tests.test_banner_snapshot import routes
from tests.test_banner_ssb import BASE, FakeOpener
from tests.test_sis import SAMPLE
from tests.test_sync_delta import FakeAdapter, rec


@pytest.fixture
def staff_client(client, db):
    user = get_user_model().objects.create_user("staff", password="x-test-pass-123", is_staff=True)
    client.force_login(user)
    return client


class Down(dict):
    """Banner not answering: every request drops the connection."""

    def __getitem__(self, path):
        def fail(params, data):
            raise http.client.RemoteDisconnected("closed")

        return fail


def page(client, name="syllabrary:schedule_sync"):
    resp = client.get(reverse(name))
    assert resp.status_code == 200
    return resp.content.decode()


def csv_folder(tmp_path):
    for name in ("terms.csv", "sections.csv"):
        shutil.copy(SAMPLE / name, tmp_path / name)
    return tmp_path


@pytest.mark.django_db
def test_sync_lists_each_new_changed_and_dropped_section():
    a = FakeAdapter([rec("1"), rec("2"), rec("3")])
    first = sync(a)
    assert [c["what"] for c in first.changes] == ["new", "new", "new"]
    assert first.changes[0] == {"what": "new", "term": "T1", "crn": "1", "section": "ENGL 1101-01", "fields": []}
    assert first.term_codes == ["T1"]

    a.sections = [rec("1", who="A9"), rec("2", times="TR 1:00 PM-2:15 PM")]
    second = sync(a)
    by_crn = {c["crn"]: c for c in second.changes}
    assert by_crn["1"]["what"] == "changed" and by_crn["1"]["fields"] == ["instructor"]
    assert by_crn["2"]["fields"] == ["meeting times"]
    assert by_crn["3"]["what"] == "dropped" and by_crn["3"]["section"] == "ENGL 1101-01"


def test_csv_upload_only_keeps_the_import_page(staff_client, settings):
    settings.SIS_ADAPTER = "csv"
    assert "Import schedule</a>" in page(staff_client, "syllabrary:browse")
    resp = staff_client.get(reverse("syllabrary:schedule_sync"))
    assert resp.status_code == 302 and resp.url == reverse("syllabrary:import_schedule")

    files = {k: SimpleUploadedFile(f"{k}.csv", (SAMPLE / f"{k}.csv").read_bytes()) for k in ("terms", "sections")}
    staff_client.post(reverse("syllabrary:import_schedule"), files)
    run = ScheduleSyncRun.objects.get()
    assert (run.kind, run.status, run.username) == ("upload", "ok", "staff")
    assert run.new > 0 and run.terms
    # An upload alone doesn't make the schedule automatic.
    assert not sync_runs.automatic_sync_on()
    html = page(staff_client, "syllabrary:import_schedule")
    assert '<h1 class="page-title">Import schedule</h1>' in html and "Manual upload" not in html


def test_failed_upload_is_recorded(staff_client):
    bad = SimpleUploadedFile("terms.csv", b"nope\n1\n")
    good = SimpleUploadedFile("sections.csv", (SAMPLE / "sections.csv").read_bytes())
    staff_client.post(reverse("syllabrary:import_schedule"), {"terms": bad, "sections": good})
    run = ScheduleSyncRun.objects.get()
    assert run.status == "failed" and "missing column" in run.error


def test_nightly_csv_sync_switches_the_menu_and_shows_the_run(staff_client, settings, tmp_path):
    settings.SIS_ADAPTER = "csv"
    settings.SIS_CSV_DIR = str(csv_folder(tmp_path))
    call_command("sync_sis", stdout=io.StringIO())
    run = ScheduleSyncRun.objects.get()
    assert (run.kind, run.status, run.adapter) == ("sync", "ok", "csv")
    assert run.new == run.sections > 0 and run.terms
    event = AuditEvent.objects.get(event="schedule.synced")
    assert event.details["status"] == "ok" and event.details["new"] == str(run.new)

    assert sync_runs.automatic_sync_on()
    html = page(staff_client)
    assert "Schedule sync</a>" in html and "Import schedule</a>" not in html
    assert "CSV files in a folder on the server" in html
    assert "Worked" in html and "New sections (" in html
    assert reverse("syllabrary:import_schedule") in html  # manual upload stays available

    upload = page(staff_client, "syllabrary:import_schedule")
    assert '<h1 class="page-title">Manual upload</h1>' in upload
    assert 'aria-current="page">Schedule sync' in upload

    # A second sync with nothing new says so.
    call_command("sync_sis", stdout=io.StringIO())
    assert "Nothing changed" in page(staff_client)


def test_a_failed_sync_shows_the_error_and_the_last_good_changes(staff_client, settings, tmp_path):
    settings.SIS_CSV_DIR = str(csv_folder(tmp_path))
    call_command("sync_sis", stdout=io.StringIO())
    (tmp_path / "terms.csv").unlink()
    with pytest.raises(CommandError, match="Can't find the schedule file"):
        call_command("sync_sis", stdout=io.StringIO())
    last = ScheduleSyncRun.objects.first()
    assert last.status == "failed" and "terms.csv" in last.error
    assert AuditEvent.objects.filter(event="schedule.synced", details__status="failed").exists()
    html = page(staff_client)
    assert "What went wrong:" in html and "terms.csv" in html
    assert "the last one that worked" in html and "New sections (" in html


def test_list_terms_is_not_a_run(settings, tmp_path, db):
    settings.SIS_CSV_DIR = str(csv_folder(tmp_path))
    call_command("sync_sis", "--list-terms", stdout=io.StringIO())
    assert not ScheduleSyncRun.objects.exists()


def test_unexpected_errors_are_recorded(settings, monkeypatch, tmp_path, db):
    settings.SIS_CSV_DIR = str(csv_folder(tmp_path))
    monkeypatch.setattr("syllabrary.management.commands.sync_sis.sync", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        call_command("sync_sis", stdout=io.StringIO())
    assert "unexpected error" in ScheduleSyncRun.objects.get().error


def test_banner_shows_sync_page_before_the_first_run(staff_client, settings):
    settings.SIS_ADAPTER = "banner_ssb"
    html = page(staff_client)
    assert "Banner class search" in html and "No automatic sync has run yet" in html
    assert "SIS_SYNC_TIME" in html
    steps = {s.key: s for s in setup_checklist.steps()}
    assert steps["schedule"].url == reverse("syllabrary:schedule_sync")


def test_banner_download_refresh_and_saved_copy(staff_client, settings, tmp_path, monkeypatch):
    settings.SIS_ADAPTER = "banner_ssb"
    settings.BANNER_SSB_URL = BASE
    settings.BANNER_SSB_SNAPSHOT_DIR = str(tmp_path)
    settings.SIS_SYNC_TERMS = []
    opener = FakeOpener(routes())
    real = BannerSSBAdapter.__init__

    def fake_init(self, *a, **kw):
        kw.setdefault("opener", opener)
        kw.setdefault("sleep", lambda s: None)
        real(self, *a, **kw)

    monkeypatch.setattr(BannerSSBAdapter, "__init__", fake_init)
    call_command("download_banner", "--term", "202708", stdout=io.StringIO())
    download = ScheduleSyncRun.objects.get()
    assert (download.kind, download.status, download.refresh_status) == ("download", "ok", "ok")
    assert download.terms == ["202708"]
    assert AuditEvent.objects.filter(event="schedule.downloaded").exists()

    call_command("sync_sis", stdout=io.StringIO())
    run = ScheduleSyncRun.objects.first()
    assert (run.kind, run.status, run.refresh_status, run.new) == ("sync", "ok", "ok", 3)

    # Banner stops answering: the sync uses the saved copy and says the refresh failed.
    opener.routes = Down()
    (tmp_path / "202708.incoming").mkdir()
    with pytest.raises(CommandError):
        call_command("sync_sis", stdout=io.StringIO())
    run = ScheduleSyncRun.objects.first()
    assert (run.status, run.refresh_status) == ("warning", "failed")
    html = page(staff_client)
    assert "Saved copy of Banner" in html and "202708" in html
    assert "stopped part way" in html and "Failed" in html
    assert "Worked, with warnings" in html


def test_banner_download_failure_is_recorded(settings, tmp_path, monkeypatch, db):
    settings.BANNER_SSB_URL = BASE
    settings.BANNER_SSB_SNAPSHOT_DIR = str(tmp_path)
    opener = FakeOpener(Down())
    real = BannerSSBAdapter.__init__
    monkeypatch.setattr(
        BannerSSBAdapter,
        "__init__",
        lambda self, *a, **kw: real(self, *a, **{**kw, "opener": opener, "sleep": lambda s: None}),
    )
    with pytest.raises(CommandError):
        call_command("download_banner", "--term", "202708", stdout=io.StringIO())
    run = ScheduleSyncRun.objects.get()
    assert run.status == "failed" and run.refresh_status == "failed" and run.error


@pytest.mark.django_db
def test_a_run_that_never_reported_back_shows_as_stopped(client, settings):
    settings.SIS_ADAPTER = "banner_ssb"
    ScheduleSyncRun.objects.create(started=timezone.now() - timedelta(hours=13))
    user = get_user_model().objects.create_user("s2", password="x-test-pass-123", is_staff=True)
    client.force_login(user)
    html = page(client)
    assert "Did not finish" in html and "never reported back" in html
    ScheduleSyncRun.objects.all().delete()
    ScheduleSyncRun.objects.create()
    assert "still running" in page(client)
    run = ScheduleSyncRun.objects.get()
    run.finished = run.started + timedelta(minutes=125)
    assert run.duration_text == "2 hours 5 minutes"
    run.finished = run.started + timedelta(minutes=40)
    assert run.duration_text == "40 minutes"


@pytest.mark.django_db
def test_next_run_from_the_setting(settings):
    settings.SIS_SYNC_TIME = "02:15"
    now = timezone.localtime().replace(hour=9, minute=0, second=0, microsecond=0)
    nxt = sync_runs.next_run(now)
    assert nxt.how == "setting" and nxt.when.hour == 2 and nxt.when.date() == (now + timedelta(days=1)).date()
    assert nxt.late  # nothing ran at 2:15 today
    ScheduleSyncRun.objects.create(started=now.replace(hour=2, minute=15))
    assert not sync_runs.next_run(now).late
    early = now.replace(hour=1)
    assert sync_runs.next_run(early).when.date() == early.date()

    settings.SIS_SYNC_TIME = "soon"
    assert sync_runs.next_run(now).how != "setting"


@pytest.mark.django_db
def test_next_run_guessed_from_the_last_two(settings):
    settings.SIS_SYNC_TIME = ""
    now = timezone.now()
    assert sync_runs.next_run(now).when is None
    last = now - timedelta(hours=6)
    ScheduleSyncRun.objects.create(started=last - timedelta(days=1))
    ScheduleSyncRun.objects.create(started=last)
    nxt = sync_runs.next_run(now)
    assert (nxt.how, nxt.late) == ("guess", False) and nxt.when == timezone.localtime(last) + timedelta(days=1)

    late = sync_runs.next_run(now + timedelta(days=1))
    assert late.late and late.when > now + timedelta(days=1)


@pytest.mark.django_db
def test_old_runs_are_pruned(monkeypatch):
    monkeypatch.setattr(ScheduleSyncRun, "KEEP", 3)
    for _ in range(5):
        sync_runs.finish(sync_runs.start(ScheduleSyncRun.UPLOAD))
    assert ScheduleSyncRun.objects.count() == 3


@pytest.mark.django_db
def test_long_change_lists_are_cut_but_counted(monkeypatch):
    monkeypatch.setattr(ScheduleSyncRun, "KEEP_CHANGES", 2)
    sync_runs.finish(sync_runs.start(ScheduleSyncRun.SYNC), sync(FakeAdapter([rec(str(i)) for i in range(5)])))
    run = ScheduleSyncRun.objects.get()
    assert len(run.changes) == 2 and run.more_changes == 3
    assert str(run).startswith("Automatic sync") and run.duration_text == "under a minute"


def test_staff_only(client, db):
    resp = client.get(reverse("syllabrary:schedule_sync"))
    assert resp.status_code == 302 and "login" in resp.url
