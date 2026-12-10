"""Give published syllabi a new version after institution, college, department
or template text changed.

Small changes are republished as soon as they are saved. A change that touches
many syllabi (more than versions.INLINE_LIMIT) is left for this command, so the
admin page doesn't time out. Syllabi in terms that have ended keep the wording
they were published with, unless --include-ended is given.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from syllabrary.models import SiteSettings
from syllabrary.versions import affected_syllabi, republish_for_shared_text


class Command(BaseCommand):
    help = "Republish published syllabi whose shared or template text changed (terms that have not ended)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--include-ended",
            action="store_true",
            help="Also update syllabi in terms that have ended. Their archive then shows today's wording.",
        )

    def handle(self, *args, include_ended=False, **options):
        started = timezone.now()
        checked = affected_syllabi(include_ended=include_ended).count()
        made = republish_for_shared_text(include_ended=include_ended)
        SiteSettings.objects.filter(pk=1, shared_text_pending__lte=started).update(shared_text_pending=None)
        self.stdout.write(
            self.style.SUCCESS(
                f"Checked {checked} published syllabi; {made} got a new version with the current shared text."
            )
        )
