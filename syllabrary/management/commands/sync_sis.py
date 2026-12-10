from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import DataError, IntegrityError

from integrations.directory.registry import refresh_enabled as directory_refresh_enabled
from integrations.sis.banner_ssb import BannerError
from integrations.sis.base import SISDataError
from integrations.sis.registry import get_adapter
from syllabrary import connection_settings as conf
from syllabrary import sync_runs
from syllabrary.models import ScheduleSyncRun
from syllabrary.sync import sync


class Command(BaseCommand):
    help = (
        "Pull terms and sections from the configured SIS adapter. Run nightly from cron or a scheduler. "
        "Without --term: every term in the CSV files, or for Banner every term that has not ended "
        "(or the SIS_SYNC_TERMS setting)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--adapter", help="Override the SIS_ADAPTER setting.")
        parser.add_argument("--term", action="append", dest="terms", help="Only sync this term code (repeatable).")
        parser.add_argument(
            "--list-terms",
            action="store_true",
            help="Only show the terms the SIS offers, with their codes. Saves nothing.",
        )
        parser.add_argument(
            "--allow-drop",
            action="store_true",
            help="Mark sections missing from the SIS as no longer listed even when that is more than a fifth "
            "of a term (or all of it). Without it, such a sync keeps them listed and prints a warning.",
        )
        parser.add_argument(
            "--no-download",
            action="store_true",
            help="Banner with BANNER_SSB_SNAPSHOT_DIR: only import the saved copy. Without it the sync first "
            "refreshes the saved terms from Banner (as download_banner does); if that fails, it imports the "
            "last complete copy and ends with an error.",
        )
        parser.add_argument(
            "--no-departments",
            action="store_true",
            help="Don't read the department table afterwards (it is read after every sync unless "
            "DEPARTMENT_SOURCE=off; it only fills gaps).",
        )
        parser.add_argument(
            "--no-directory",
            action="store_true",
            help="Don't refresh the instructor directory afterwards (it is refreshed after every sync when "
            "INSTRUCTOR_DIRECTORY_SOURCE is set and the refresh is on).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Sync even when automatic sync is paused (SIS_SYNC_ENABLED=false, or turned off on the "
            "Connections page).",
        )
        parser.add_argument("--by", default="", help="The person who started this run, for the Schedule sync page.")

    def say(self, message: str) -> None:
        self.stdout.write(message)
        self.stdout.flush()

    def handle(self, *args, no_directory=False, no_departments=False, force=False, by="", **options):
        # The instructor directory is refreshed after the schedule, so new instructors are matched,
        # and even when the schedule sync failed (the two don't depend on each other). Then the
        # department table fills in departments for any new subjects.
        schedule_error = None
        self.by = by
        if not options.get("list_terms") and not force and not conf.value("SIS_SYNC_ENABLED"):
            self.stdout.write(
                "Automatic schedule sync is paused (Connections page, or SIS_SYNC_ENABLED=false), so the "
                "schedule was not changed. Use --force to sync anyway."
            )
        else:
            try:
                self._schedule(*args, **options)
            except CommandError as exc:
                schedule_error = exc
        directory_error = ""
        if not options.get("list_terms") and not no_directory and directory_refresh_enabled():
            from .sync_directory import run_refresh

            directory_error = run_refresh(self, trigger="sync_sis")
        if not options.get("list_terms") and not no_departments and schedule_error is None:
            from integrations.departments.registry import configured as departments_configured

            if departments_configured():
                from .sync_departments import run_refresh as refresh_departments

                # New subjects in the schedule get a department. A failure is shown on the Departments
                # page and Site check, and doesn't fail the schedule sync.
                refresh_departments(self, trigger="sync_sis")
        if directory_error and schedule_error is None:
            raise CommandError(directory_error)
        if schedule_error is not None:
            raise schedule_error

    def _schedule(
        self, *args, adapter=None, terms=None, list_terms=False, allow_drop=False, no_download=False, **options
    ):
        if list_terms:
            return self._sync(adapter, terms, list_terms, allow_drop, no_download)
        # Every run is recorded for the Schedule sync page, including one that fails.
        self.run = sync_runs.start(
            ScheduleSyncRun.SYNC, adapter=adapter or settings.SIS_ADAPTER or "csv", username=self.by
        )
        self.refresh = ("", "")
        try:
            result, failures = self._sync(adapter, terms, list_terms, allow_drop, no_download)
        except CommandError as exc:
            sync_runs.finish(
                self.run, error=str(exc), terms=terms, refresh_status=self.refresh[0], refresh_note=self.refresh[1]
            )
            raise
        except Exception as exc:
            sync_runs.finish(self.run, error=f"Stopped by an unexpected error: {exc}", terms=terms)
            raise
        sync_runs.finish(
            self.run,
            result,
            terms=getattr(result, "term_codes", None) or terms,
            refresh_status=self.refresh[0],
            refresh_note=self.refresh[1],
            warnings=failures,
        )
        if failures:
            raise CommandError(" ".join(failures))

    def _sync(self, adapter, terms, list_terms, allow_drop, no_download):
        failures = []
        try:
            sis = get_adapter(adapter)
            if hasattr(sis, "progress"):
                sis.progress = self.say
            if list_terms:
                for t in getattr(sis, "list_offered_terms", sis.list_terms)():
                    self.stdout.write(f"{t.code}  {t.name}")
                return None
            if getattr(sis, "snapshot", None) is not None and not no_download:
                failures = self._download(sis, terms)
            result = sync(sis, terms, allow_drop=allow_drop)
        except FileNotFoundError as exc:
            raise CommandError(
                f"Can't find the schedule file {exc.filename}. Put terms.csv and sections.csv in that "
                "folder (on a Docker install: the data/schedule folder), or upload them from the "
                "schedule upload page."
            ) from exc
        except LookupError as exc:  # unknown adapter name
            raise CommandError(f"{exc}. Check SIS_ADAPTER in your settings, or the --adapter you typed.") from exc
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc)) from exc
        except SISDataError as exc:
            raise CommandError(str(exc)) from exc
        except (IntegrityError, DataError) as exc:
            raise CommandError(
                f"The database refused part of the schedule ({exc}). Usually a value is too long or a CRN "
                "appears twice in one term. Check the data and run the sync again."
            ) from exc
        except UnicodeDecodeError as exc:
            raise CommandError("A schedule file is not UTF-8 text. Save it as 'CSV UTF-8' and try again.") from exc
        except BannerError as exc:
            raise CommandError(f"Banner class search: {exc}") from exc
        except OSError as exc:  # network failures, unreadable files
            raise CommandError(f"Could not read the schedule: {exc}") from exc
        line = (
            f"Synced {result.terms} terms and {result.sections} sections: {result.new} new, "
            f"{result.changed} changed, {result.dropped} no longer listed. "
        )
        if getattr(sis, "fetches_descriptions", False):
            line += f"Fetched {result.descriptions} course descriptions. "
        line += f"{result.reassigned} syllabi given to a new instructor of record."
        self.stdout.write(self.style.SUCCESS(line))
        for warning in result.warnings:
            self.stderr.write(self.style.WARNING(f"Warning: {warning}"))
        return result, failures

    def _download(self, sis, terms) -> list[str]:
        from integrations.sis.banner_snapshot import BannerDownloader, terms_to_download

        snapshot = sis.snapshot
        if not sis.base_url:
            message = "BANNER_SSB_URL is not set, so the saved copy was not refreshed."
            self.refresh = (ScheduleSyncRun.FAILED, message)
            return [message]
        codes = terms_to_download(snapshot, terms)
        if not codes:
            raise CommandError(
                "No Banner data is saved yet. Say which terms to download, for example --term 202702 "
                "(--list-terms shows the codes), or set SIS_SYNC_TERMS."
            )
        results, failures = BannerDownloader(sis, snapshot.root, progress=self.say).download(codes)
        for r in results:
            self.stdout.write(r.summary())
            for warning in r.warnings:
                self.stderr.write(self.style.WARNING(f"Warning: {warning}"))
        for failure in failures:
            self.stderr.write(self.style.WARNING(f"Warning: {failure}"))
        self.refresh = (
            ScheduleSyncRun.FAILED if failures else ScheduleSyncRun.OK,
            " ".join([r.summary() for r in results] + failures),
        )
        return failures
