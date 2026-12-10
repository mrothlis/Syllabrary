from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from integrations.sis.banner_snapshot import BannerDownloader, terms_to_download
from integrations.sis.banner_ssb import BannerError, BannerSSBAdapter
from syllabrary import sync_runs
from syllabrary.models import ScheduleSyncRun


class Command(BaseCommand):
    help = (
        "Save terms from Banner's public class search into BANNER_SSB_SNAPSHOT_DIR, for sync_sis to read. "
        "A download that stops is picked up where it stopped the next time, and until a term finishes "
        "the last complete copy stays in use. Without --term: SIS_SYNC_TERMS, or the terms already saved."
    )

    def add_arguments(self, parser):
        parser.add_argument("--term", action="append", dest="terms", help="Download this term code (repeatable).")
        parser.add_argument(
            "--fresh", action="store_true", help="Start a stopped download over instead of picking it up."
        )
        parser.add_argument(
            "--list-terms", action="store_true", help="Only show the terms Banner offers, with their codes."
        )

    def say(self, message: str) -> None:
        self.stdout.write(message)
        self.stdout.flush()

    def handle(self, *args, terms=None, fresh=False, list_terms=False, **options):
        root = getattr(settings, "BANNER_SSB_SNAPSHOT_DIR", "")
        if not root:
            raise CommandError(
                "Set BANNER_SSB_SNAPSHOT_DIR to a folder for the saved Banner data (for example /data/banner), "
                "then run this again."
            )
        try:
            adapter = BannerSSBAdapter(snapshot_dir=root, progress=self.say)
            if not adapter.base_url:
                raise BannerError("Set BANNER_SSB_URL, e.g. https://banner.example.edu/StudentRegistrationSsb")
            if list_terms:
                for t in adapter.list_offered_terms():
                    self.stdout.write(f"{t.code}  {t.name}")
                return
            codes = terms_to_download(adapter.snapshot, terms)
            if not codes:
                raise CommandError(
                    "Say which terms to download, for example --term 202702 (--list-terms shows the codes), "
                    "or set SIS_SYNC_TERMS."
                )
        except BannerError as exc:
            raise CommandError(f"Banner class search: {exc}") from exc
        except OSError as exc:
            raise CommandError(f"Could not read the Banner data in {root}: {exc}") from exc
        run = sync_runs.start(ScheduleSyncRun.DOWNLOAD, adapter="banner_ssb")
        try:
            results, failures = BannerDownloader(adapter, root, progress=self.say).download(codes, fresh=fresh)
        except (BannerError, OSError) as exc:
            message = (
                f"Banner class search: {exc}"
                if isinstance(exc, BannerError)
                else f"Could not save the Banner data in {root}: {exc}"
            )
            sync_runs.finish(run, terms=codes, refresh_status=ScheduleSyncRun.FAILED, error=message)
            raise CommandError(message) from exc
        warnings = [w for r in results for w in r.warnings]
        sync_runs.finish(
            run,
            terms=codes,
            refresh_status=ScheduleSyncRun.FAILED if failures else ScheduleSyncRun.OK,
            refresh_note=" ".join([r.summary() for r in results] + failures),
            error=" ".join(failures) if failures and not results else "",
            warnings=warnings + (failures if results else []),
        )
        for result in results:
            self.stdout.write(self.style.SUCCESS(result.summary()))
            for warning in result.warnings:
                self.stderr.write(self.style.WARNING(f"Warning: {warning}"))
        if failures:
            raise CommandError(" ".join(failures))
