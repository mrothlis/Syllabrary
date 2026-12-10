"""Saved Banner data: download, resume, retry and sync from the saved copy (no network)."""

import http.client
import io
import json
import os
import urllib.error

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from integrations.sis.banner_snapshot import BannerDownloader, BannerSnapshot
from integrations.sis.banner_ssb import BannerError, BannerSSBAdapter
from syllabrary.models import Course, Department, Section, Term
from syllabrary.sync import sync
from tests.test_banner_ssb import BASE, ROUTES, FakeOpener, catalog_route

SYLLABUS = "<span>Learning Objectives:</span> 1. Explain causes. 2. Compare sources."


def routes(**extra):
    r = dict(ROUTES)
    r["/ssb/searchResults/getSyllabus"] = lambda p, d: SYLLABUS
    r["/ssb/courseSearchResults/courseSearchResults"] = catalog_route
    r.update(extra)
    return r


def client(opener, root=None, **kw):
    kw.setdefault("descriptions", True)
    kw.setdefault("outcomes", True)
    return BannerSSBAdapter(base_url=BASE, opener=opener, sleep=lambda s: None, snapshot_dir=root or "", **kw)


def download(tmp_path, opener=None, code="202708", **kw):
    opener = opener or FakeOpener(routes())
    messages = []
    d = BannerDownloader(client(opener, tmp_path), tmp_path, progress=messages.append, **kw)
    return d.download([code]), opener, messages


def test_download_saves_pages_courses_and_catalog(tmp_path):
    (results, failures), opener, messages = download(tmp_path)
    assert failures == []
    r = results[0]
    assert (r.sections, r.courses, r.catalog) == (3, 2, True)
    assert r.fetched == {"descriptions": 2, "outcomes": 2}
    term = tmp_path / "202708"
    assert json.loads((term / "snapshot.json").read_text())["sections"] == 3
    assert sorted(p.name for p in (term / "descriptions").iterdir()) == ["HIST_2111.html", "MUSC_4900.html"]
    assert not (tmp_path / "202708.incoming").exists()
    assert (tmp_path / "terms.json").exists()
    assert any("read 3 of 3 sections" in m for m in messages)


@pytest.mark.django_db
def test_sync_reads_the_saved_copy_without_banner(tmp_path):
    download(tmp_path)
    offline = BannerSSBAdapter(base_url="", snapshot_dir=tmp_path, opener=FakeOpener({}), descriptions=True)
    assert [(t.code, t.name) for t in offline.list_terms()] == [("202708", "Fall 2027")]
    result = sync(offline)
    assert result.sections == 3 and offline.opener.calls == []
    assert Term.objects.count() == 1  # only the saved term, not every term Banner lists
    course = Course.objects.get(subject="HIST", number="2111")
    assert course.description == "Survey of early history."
    assert course.learning_outcomes == "Explain causes.\nCompare sources."
    assert {d.subject for d in offline.list_departments("202708")} == {"ENGL", "HIST", "MATH"}


def test_missing_term_says_to_download(tmp_path):
    offline = BannerSSBAdapter(base_url="", snapshot_dir=tmp_path)
    with pytest.raises(BannerError, match="download_banner --term 202702"):
        offline.list_sections("202702")


def test_dropped_connection_is_retried(tmp_path):
    calls = {"n": 0}

    def flaky(p, d):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
        return "<section>Text</section>"

    (results, failures), _, messages = download(
        tmp_path, FakeOpener(routes(**{"/ssb/searchResults/getCourseDescription": flaky}))
    )
    assert failures == [] and results[0].fetched["descriptions"] == 2
    assert sum("Trying again" in m for m in messages) == 2


def test_not_found_is_not_retried():
    def missing(p, d):
        raise urllib.error.HTTPError("x", 404, "Not Found", {}, None)

    a = client(FakeOpener({"/ssb/classSearch/getTerms": missing}))
    with pytest.raises(BannerError, match="404"):
        a.list_offered_terms()
    assert len(a.opener.calls) == 1


def test_a_failed_download_keeps_the_last_copy_and_resumes(tmp_path):
    download(tmp_path)
    before = (tmp_path / "202708" / "snapshot.json").read_text()

    seen = []

    def outcome_then_break(p, d):
        seen.append(d)
        if len(seen) > 1:
            raise http.client.RemoteDisconnected("closed")
        return SYLLABUS

    # Descriptions all stale, outcomes break after one: the term isn't replaced.
    for f in (tmp_path / "202708" / "descriptions").iterdir():
        os.utime(f, (0, 0))
    (results, failures), _, _ = download(
        tmp_path,
        FakeOpener(routes(**{"/ssb/searchResults/getSyllabus": outcome_then_break})),
        refresh_days=0,
        refresh_per_run=10,
    )
    assert results == [] and "was not downloaded" in failures[0] and "last complete copy" in failures[0]
    assert (tmp_path / "202708" / "snapshot.json").read_text() == before
    assert (tmp_path / "202708.incoming" / "outcomes").exists()

    # Next run: only what's missing is asked for.
    (results, failures), opener, _ = download(tmp_path, refresh_days=0, refresh_per_run=10)
    assert failures == []
    r = results[0]
    assert r.resumed["descriptions"] == 2 and r.fetched["descriptions"] == 0
    assert r.resumed["outcomes"] == 1 and r.fetched["outcomes"] == 1
    assert (tmp_path / "202708.previous" / "snapshot.json").read_text() == before


def test_fresh_descriptions_are_kept_and_stale_ones_refreshed_within_budget(tmp_path):
    download(tmp_path)
    (results, _), opener, _ = download(tmp_path)
    assert results[0].kept == {"descriptions": 2, "outcomes": 2} and results[0].fetched["descriptions"] == 0
    assert not [c for c in opener.calls if c[0].endswith("getCourseDescription")]

    for f in (tmp_path / "202708" / "descriptions").iterdir():
        os.utime(f, (0, 0))
    (results, _), _, _ = download(tmp_path, refresh_per_run=1)
    assert results[0].fetched["descriptions"] == 1 and results[0].kept["descriptions"] == 1


def test_no_catalog_still_saves_the_term(tmp_path):
    def refused(p, d):
        return {"success": False}

    (results, failures), _, _ = download(
        tmp_path, FakeOpener(routes(**{"/ssb/courseSearchResults/courseSearchResults": refused}))
    )
    assert failures == [] and results[0].catalog is False and results[0].warnings
    assert BannerSnapshot(tmp_path).list_departments("202708") == []


def test_term_codes_cannot_leave_the_folder(tmp_path):
    with pytest.raises(BannerError):
        BannerSnapshot(tmp_path).term_dir("../etc")


@pytest.mark.django_db
def test_commands_download_and_sync(tmp_path, settings, monkeypatch):
    settings.SIS_ADAPTER = "banner_ssb"
    settings.BANNER_SSB_URL = BASE
    settings.BANNER_SSB_SNAPSHOT_DIR = str(tmp_path)
    settings.BANNER_SSB_DESCRIPTIONS = True
    settings.SIS_SYNC_TERMS = []
    opener = FakeOpener(routes())
    real = BannerSSBAdapter.__init__

    def fake_init(self, *a, **kw):
        kw.setdefault("opener", opener)
        kw.setdefault("sleep", lambda s: None)
        real(self, *a, **kw)

    monkeypatch.setattr(BannerSSBAdapter, "__init__", fake_init)

    with pytest.raises(CommandError, match="Say which terms"):
        call_command("download_banner", stdout=io.StringIO())
    out = io.StringIO()
    call_command("download_banner", "--term", "202708", stdout=out)
    assert "Saved term 202708: 3 sections in 2 courses" in out.getvalue()

    asked = len(opener.calls)
    call_command("sync_sis", "--no-download", stdout=io.StringIO())  # imports only
    assert len(opener.calls) == asked and Section.objects.count() == 3

    out = io.StringIO()
    call_command("sync_sis", stdout=out)  # refreshes the saved term, then syncs it
    assert "Saved term 202708" in out.getvalue() and len(opener.calls) > asked
    assert "Synced 1 terms and 3 sections: 0 new" in out.getvalue()

    call_command("sync_departments", "--term", "202708", stdout=io.StringIO())
    assert Department.objects.filter(name="History Dept").exists()


def test_download_needs_a_folder(settings):
    settings.BANNER_SSB_SNAPSHOT_DIR = ""
    with pytest.raises(CommandError, match="BANNER_SSB_SNAPSHOT_DIR"):
        call_command("download_banner", "--term", "202708")
