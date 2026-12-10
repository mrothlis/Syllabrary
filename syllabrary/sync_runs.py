"""Record each schedule sync, Banner download and CSV upload, for the Schedule sync page.

``sync_sis``, ``download_banner`` and the upload page each call ``start()``
before they begin and ``finish()`` when they end, whether they worked or not.
``finish()`` also adds a ``schedule.synced`` (or ``schedule.downloaded``)
event to the audit trail. Uploads keep their own ``schedule.imported`` event.

The page also says when the next automatic sync should run: SIS_SYNC_TIME
if it is set, otherwise a guess from the last automatic syncs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.conf import settings
from django.utils import timezone

from . import audit
from . import connection_settings as conf
from .models import ScheduleSyncRun

# The page warns when an automatic sync is this late.
LATE_AFTER = timedelta(hours=2)


SOURCE_LABELS = {
    "csv": "CSV files in a folder on the server",
    "sql": "a read-only view of your SIS database",
    "banner_ssb": "Banner class search",
}


def source_label(adapter: str) -> str:
    return SOURCE_LABELS.get(adapter or "csv", f"the {adapter} adapter")


def automatic_sync_on() -> bool:
    """True when the schedule comes in by itself, so the Schedule sync page replaces Import schedule.

    That is any adapter other than the CSV files (Banner, or an add-on
    adapter), or CSV files read from a folder by a sync that has run at least once.
    """
    if (getattr(settings, "SIS_ADAPTER", "csv") or "csv") != "csv":
        return True
    return ScheduleSyncRun.objects.filter(kind=ScheduleSyncRun.SYNC).exists()


def start(kind: str, adapter: str = "", username: str = "") -> ScheduleSyncRun | None:
    """Mark a run as started. Never stops the sync itself if the database can't take the row."""
    try:
        return ScheduleSyncRun.objects.create(kind=kind, adapter=adapter[:40], username=username[:150])
    except Exception:  # the record is a nice-to-have; the sync itself matters more
        return None


def finish(
    run: ScheduleSyncRun | None,
    result=None,
    error: str = "",
    terms=None,
    refresh_status: str = "",
    refresh_note: str = "",
    warnings=(),
    request=None,
) -> None:
    """Save how a run ended, add it to the audit trail, and drop runs past ScheduleSyncRun.KEEP."""
    if run is None:
        return
    all_warnings = list(warnings) + list(getattr(result, "warnings", []) or [])
    run.finished = timezone.now()
    run.error = error
    run.warnings = all_warnings
    run.refresh_status = refresh_status
    run.refresh_note = refresh_note
    if terms is not None:
        run.terms = list(terms)
    if result is not None:
        for f in ("sections", "new", "changed", "dropped", "held_back", "reassigned"):
            setattr(run, f, getattr(result, f, 0) or 0)
        run.changes = list(getattr(result, "changes", []) or [])[: ScheduleSyncRun.KEEP_CHANGES]
    if error:
        run.status = ScheduleSyncRun.FAILED
    elif all_warnings or refresh_status == ScheduleSyncRun.FAILED:
        run.status = ScheduleSyncRun.WARNING
    else:
        run.status = ScheduleSyncRun.OK
    run.save()
    if run.kind != ScheduleSyncRun.UPLOAD:
        audit.record(
            "schedule.downloaded" if run.kind == ScheduleSyncRun.DOWNLOAD else "schedule.synced",
            request,
            include_ip=request is not None,
            id=run.pk,
            status=run.status,
            adapter=run.adapter,
            terms=",".join(run.terms),
            sections=run.sections,
            new=run.new,
            changed=run.changed,
            dropped=run.dropped,
            held_back=run.held_back,
            error=error[:300],
        )
    old = ScheduleSyncRun.objects.values_list("pk", flat=True)[ScheduleSyncRun.KEEP :]
    ScheduleSyncRun.objects.filter(pk__in=list(old)).delete()


@dataclass
class NextRun:
    when: datetime | None
    how: str  # "setting", "guess" or ""
    late: bool = False


def sync_time() -> time | None:
    raw = (conf.value("SIS_SYNC_TIME") or "").strip()
    if not raw:
        return None
    try:
        hours, minutes = raw.split(":")
        return time(int(hours), int(minutes))
    except ValueError:
        return None


def next_run(now: datetime | None = None) -> NextRun:
    """When the next automatic sync should start, and whether one is late.

    Syllabrary can't see cron, systemd or Task Scheduler. SIS_SYNC_TIME
    (HH:MM in TIME_ZONE) says when the sync is scheduled. Without it, when the
    last two automatic syncs started about a day apart, the next one is
    expected a day after the last.
    """
    now = timezone.localtime(now or timezone.now())
    runs = list(ScheduleSyncRun.objects.filter(kind=ScheduleSyncRun.SYNC).values_list("started", flat=True)[:2])
    last = timezone.localtime(runs[0]) if runs else None
    at = sync_time()
    if at is not None:
        today = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
        upcoming = today if today > now else today + timedelta(days=1)
        due = upcoming - timedelta(days=1)  # the most recent scheduled start
        late = now - due > LATE_AFTER and (last is None or last < due - timedelta(minutes=5))
        return NextRun(upcoming, "setting", late)
    if len(runs) == 2 and timedelta(hours=20) <= runs[0] - runs[1] <= timedelta(hours=28):
        expected = last + timedelta(days=1)
        late = now - expected > LATE_AFTER
        if late:  # say when the next one should come instead
            while expected <= now:
                expected += timedelta(days=1)
        return NextRun(expected, "guess", late)
    return NextRun(None, "")


def saved_banner_terms() -> list[dict]:
    """The terms in the saved Banner copy (BANNER_SSB_SNAPSHOT_DIR), newest first."""
    root = getattr(settings, "BANNER_SSB_SNAPSHOT_DIR", "")
    if not root or (getattr(settings, "SIS_ADAPTER", "") or "") != "banner_ssb":
        return []
    from integrations.sis.banner_snapshot import BannerSnapshot

    snapshot = BannerSnapshot(root)
    out = []
    try:
        codes = snapshot.saved_terms()
        for code in codes:
            manifest = snapshot.manifest(code) or {}
            finished = manifest.get("finished")
            try:
                saved = datetime.fromisoformat(finished) if finished else None
            except ValueError:
                saved = None
            out.append(
                {
                    "code": code,
                    "saved": saved,
                    "sections": manifest.get("sections"),
                    "courses": manifest.get("courses"),
                    "stopped": (snapshot.root / f"{code}.incoming").exists(),
                }
            )
    except (OSError, ValueError):
        return out
    return out
