"""Make a copy of the production database safe to use as a test or development site.

The usual way to refresh a test site is to restore last night's production
backup onto it, then run this once. It refuses to run on the production site
(SYLLABRARY_ENVIRONMENT must be test or development).

Always:
  - signs everyone out (deletes every session copied from production);
  - replaces the LMS (LTI) signing key, so the test site doesn't hold the
    production site's private key, and clears one-time LTI launch records;
  - clears production's backup, health-check and alert history, so the test
    site's Site check page describes the test site.

With --anonymize, also:
  - replaces every login's email and name (except administrators') and every
    instructor and directory email and sign-in ID with made-up values;
  - deletes faculty CVs;
  - deletes the audit trail copied from production (who did what, and from
    which network address) and starts a new one.

Syllabi, courses, sections and instructor names are kept: they are public on
the production site already.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from integrations.lms import keys
from integrations.models import LTIHandoff, LTIKey, LTIState, LTIUsedToken
from syllabrary import audit
from syllabrary.models import (
    AuditChainHead,
    AuditEvent,
    DirectoryPerson,
    FacultyProfile,
    HealthAlert,
    Heartbeat,
    Instructor,
)


class Command(BaseCommand):
    help = "Prepare a restored copy of production for use as a test site (refuses to run in production)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--anonymize",
            action="store_true",
            help="Also replace personal details (emails, sign-in IDs, CVs, the audit trail) with made-up values.",
        )

    def handle(self, *args, anonymize=False, **options):
        env = settings.SYLLABRARY_ENVIRONMENT
        if env == "production":
            raise CommandError(
                "This site is set as production (SYLLABRARY_ENVIRONMENT). Run this only on a test or "
                "development copy: set SYLLABRARY_ENVIRONMENT=test in its settings first."
            )
        with transaction.atomic():
            done = self._always()
            if anonymize:
                done += self._anonymize()
            audit.record("test_copy.prepared", environment=env, anonymized=anonymize)
        for line in done:
            self.stdout.write(f"  {line}")
        self.stdout.write(self.style.SUCCESS(f"This {env} copy is ready to use."))

    def _always(self) -> list[str]:
        sessions = Session.objects.all().delete()[0]
        old_keys = LTIKey.objects.count()
        LTIKey.objects.all().delete()
        keys.create_key()
        for model in (LTIState, LTIHandoff, LTIUsedToken):
            model.objects.all().delete()
        Heartbeat.objects.all().delete()
        HealthAlert.objects.all().delete()
        lines = [f"Signed everyone out ({sessions} session(s) removed)."]
        if old_keys:
            lines.append(
                "Replaced the LMS signing key. To launch this test site from a test LMS, register it there "
                "with this site's own addresses (LMS setup page)."
            )
        lines.append("Cleared production's backup, health-check and alert history.")
        return lines

    def _anonymize(self) -> list[str]:
        users = get_user_model().objects.filter(is_superuser=False, is_staff=False)
        for user in users.only("pk"):
            user.email = f"user{user.pk}@example.invalid"
            user.first_name = "Test"
            user.last_name = f"User {user.pk}"
            user.save(update_fields=["email", "first_name", "last_name"])
        for instructor in Instructor.objects.exclude(email="").only("pk"):
            instructor.email = f"instructor{instructor.pk}@example.invalid"
            instructor.save(update_fields=["email"])
        for person in DirectoryPerson.objects.only("pk"):
            person.email = f"person{person.pk}@example.invalid"
            person.sso_id = f"test-sso-{person.pk}"
            person.save(update_fields=["email", "sso_id"])
        cvs = FacultyProfile.objects.all().delete()[0]
        # A bulk delete: AuditEvent.delete() refuses one-by-one deletion elsewhere.
        events = AuditEvent.objects.all().delete()[0]
        AuditChainHead.objects.update(last_hash="")
        return [
            f"Replaced the emails and names of {users.count()} login(s) (administrators kept theirs).",
            "Replaced instructor and directory emails and sign-in IDs.",
            f"Deleted {cvs} faculty CV(s).",
            f"Deleted {events} audit event(s) copied from production; a new audit trail starts now.",
        ]
