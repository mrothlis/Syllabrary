"""First-run setup that is safe to repeat: runs every time the container starts.

- Creates the first administrator from DJANGO_SUPERUSER_USERNAME,
  DJANGO_SUPERUSER_PASSWORD and (optionally) DJANGO_SUPERUSER_EMAIL, if those
  are set and that user doesn't exist yet. Useful on cloud platforms where
  there's no terminal to run createsuperuser in.
- Loads a starter syllabus template if there is no template at all.
  SYLLABRARY_STARTER_TEMPLATE picks it: generic (the default, a neutral
  template), usg (the University System of Georgia example) or false (none).
- Sets the institution name from SYLLABRARY_INSTITUTION_NAME (or
  --institution) while the site still shows the placeholder "Your
  Institution". A name changed in the admin is never overwritten.
Nothing that already exists is changed.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand

from syllabrary.models import SiteSettings, SyllabusTemplate

STARTER_COMMANDS = {"generic": "load_starter_template", "true": "load_starter_template", "usg": "load_usg_template"}
OFF = {"0", "false", "no", "off", "none"}


class Command(BaseCommand):
    help = "Create the first admin from environment variables and load the starter template, if missing."

    def add_arguments(self, parser):
        parser.add_argument(
            "--institution",
            default=None,
            help="Your institution's name, shown on every page. Default: the SYLLABRARY_INSTITUTION_NAME setting.",
        )

    def handle(self, *args, institution=None, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
        User = get_user_model()
        if username and password:
            if User.objects.filter(username=username).exists():
                self.stdout.write(f"Administrator {username} already exists.")
            else:
                User.objects.create_superuser(username, os.environ.get("DJANGO_SUPERUSER_EMAIL", ""), password)
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Created administrator {username}. You can now remove DJANGO_SUPERUSER_PASSWORD from the settings."
                    )
                )
        choice = os.environ.get("SYLLABRARY_STARTER_TEMPLATE", "generic").strip().lower() or "generic"
        command = STARTER_COMMANDS.get(choice)
        if command is None and choice not in OFF:
            # A warning, not an error: this runs at every start, and a typo must not stop the site.
            self.stderr.write(
                f"SYLLABRARY_STARTER_TEMPLATE={choice!r} is not recognised, so no starter template was loaded. "
                "Use generic, usg or false."
            )
        if command and not SyllabusTemplate.objects.exists():
            call_command(command, stdout=self.stdout)
        self._institution(institution if institution is not None else os.environ.get("SYLLABRARY_INSTITUTION_NAME", ""))

    def _institution(self, name: str) -> None:
        name = name.strip()[:200]
        site = SiteSettings.load()
        if not site.is_unbranded:
            return
        if name and name != "Your Institution":
            site.institution_name = name
            site.save(update_fields=["institution_name"])
            self.stdout.write(self.style.SUCCESS(f"Institution name set to {name}."))
        else:
            self.stdout.write(
                self.style.WARNING(
                    "The site still says “Your Institution”. Set SYLLABRARY_INSTITUTION_NAME, or change it in "
                    "the admin under Site settings."
                )
            )
