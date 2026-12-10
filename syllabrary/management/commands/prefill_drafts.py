"""Add catalog text to draft syllabi whose sections are still empty.

New syllabi start with the course description and learning outcomes from the
SIS. Drafts created before that text was available (for example, drafts made
by `import_syllabi`, or before learning outcomes were loaded) can be filled in
with this command.

Only drafts that have never been published are changed, and only sections
that are blank. Nothing an instructor wrote is replaced.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from syllabrary import richtext
from syllabrary.models import Syllabus


class Command(BaseCommand):
    help = "Fill blank description and learning-outcome sections of unpublished drafts from the course catalog."

    def add_arguments(self, parser):
        parser.add_argument("--term", help="Only drafts for this term code.")
        parser.add_argument(
            "--section",
            action="append",
            dest="keys",
            choices=sorted(Syllabus.CATALOG_FIELDS),
            help="Only this template section (repeatable). Default: all of them.",
        )
        parser.add_argument("--dry-run", action="store_true", help="Report what would change without saving.")

    def handle(self, *args, term=None, keys=None, dry_run=False, **options):
        keys = keys or sorted(Syllabus.CATALOG_FIELDS)
        drafts = Syllabus.objects.filter(status=Syllabus.Status.DRAFT, versions__isnull=True).select_related(
            "course", "template"
        )
        if term:
            drafts = drafts.filter(term__code=term)
        counts = dict.fromkeys(keys, 0)
        touched = 0
        with transaction.atomic():
            for syllabus in drafts:
                template_keys = {s.key for s in syllabus.template.sections.all() if not s.locked}
                changed = False
                for key in keys:
                    if key not in template_keys or not richtext.is_blank(syllabus.content.get(key, "")):
                        continue
                    text = syllabus.catalog_text(key)
                    if text.strip():
                        syllabus.content[key] = text
                        counts[key] += 1
                        changed = True
                if changed:
                    touched += 1
                    if not dry_run:
                        syllabus.save(update_fields=["content", "updated"])
        verb = "Would fill" if dry_run else "Filled"
        detail = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in counts.items())
        self.stdout.write(self.style.SUCCESS(f"{verb} {touched} drafts ({detail})."))
