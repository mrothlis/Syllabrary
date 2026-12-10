"""Set up a test install in one step, with fictional sample data only."""

import secrets
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand

from integrations.sis.csv_adapter import CSVAdapter
from syllabrary.accounts import create_login
from syllabrary.models import College, Department, Instructor, Section, SharedSection, Syllabus, SyllabusTemplate
from syllabrary.sync import sync

# The fictional sample schedule (sample_data/ in the source tree, /app/sample_data in Docker).
SAMPLE_DIR = Path(__file__).resolve().parents[3] / "sample_data"


class Command(BaseCommand):
    help = (
        "Load the starter template and the sample schedule, create an admin account and "
        "a login for each sample instructor, and publish one example syllabus. Safe to re-run."
    )

    def add_arguments(self, parser):
        parser.add_argument("--admin-username", default="admin")
        parser.add_argument("--admin-password", help="Default: a random password, printed once.")
        parser.add_argument(
            "--csv-dir",
            default=str(SAMPLE_DIR),
            help="Schedule CSV folder. Default: the fictional sample schedule that comes with Syllabrary.",
        )

    def handle(self, *args, admin_username, admin_password, csv_dir, **options):
        call_command("load_starter_template", stdout=self.stdout)
        result = sync(CSVAdapter(directory=csv_dir))
        self.stdout.write(f"Imported {result.terms} terms and {result.sections} sections.")

        User = get_user_model()
        lines = []
        if not User.objects.filter(username=admin_username).exists():
            pw = admin_password or secrets.token_urlsafe(9)
            User.objects.create_superuser(admin_username, "", pw)
            lines.append(f"  admin (all access)    {admin_username} / {pw}")
        for inst in Instructor.objects.filter(user__isnull=True):
            created = create_login(inst)
            if created:
                lines.append(f"  faculty: {inst.name:<14} {created[0]} / {created[1]}")

        self._example_shared_sections()
        example = self._example_syllabus()
        if lines:
            self.stdout.write(self.style.SUCCESS("\nAccounts created (passwords are shown only now):"))
            self.stdout.write("\n".join(lines))
        else:
            self.stdout.write("\nAccounts already exist; no new passwords.")
        if example:
            self.stdout.write(f"\nExample published syllabus: {example.get_absolute_url()}")

    def _example_syllabus(self):
        section = Section.objects.filter(instructors__user__isnull=False).order_by("term__code", "crn").first()
        if not section or Syllabus.objects.filter(sections=section).exists():
            return None
        owner = section.instructors.filter(user__isnull=False).first().user
        s = Syllabus.objects.create(
            course=section.course,
            term=section.term,
            template=SyllabusTemplate.default(),
            owner=owner,
            content={
                "description": section.course.description or "Course description goes here.",
                "instructor_info": "Office hours: Mondays and Wednesdays, 1:00 to 2:00, Example Hall 210.",
                "schedule": "Week 1: Introduction\nWeek 2: First topic\nWeek 3: Second topic",
                "learning_outcomes": "Example outcome one\nExample outcome two",
                "required_materials": "Example Textbook, 1st ed., ISBN 978-0-00-000000-0",
                "grading": "Assignments: 50%\nExams: 50%",
                "attendance": (
                    "<p>Attendance is taken at the start of each class.</p>"
                    "<h3>How absences affect your grade</h3>"
                    "<table><caption>Example attendance scale</caption>"
                    '<thead><tr><th scope="col">Absences</th><th scope="col">Effect</th></tr></thead>'
                    "<tbody><tr><td>0 to 3</td><td>None</td></tr>"
                    "<tr><td>4 to 6</td><td>Final grade lowered by 5 points</td></tr>"
                    "<tr><td>7 or more</td><td>Talk to your instructor about withdrawing</td></tr></tbody></table>"
                ),
            },
        )
        s.sections.set([section])
        s.publish(note="Example syllabus.")
        return s

    def _example_shared_sections(self):
        """A fictional college and department with shared text, to show how cascading works."""
        if College.objects.exists() or SharedSection.objects.exists():
            return
        college = College.objects.create(name="Example College of Arts and Sciences")
        english, _ = Department.objects.get_or_create(
            name="Example Department of English", defaults={"subjects": "ENGL"}
        )
        math, _ = Department.objects.get_or_create(
            name="Example Department of Mathematics", defaults={"subjects": "MATH"}
        )
        Department.objects.filter(pk__in=[english.pk, math.pk]).update(college=college)
        SharedSection.objects.create(
            name="Example institution integrity statement",
            section_key="academic_integrity",
            mode=SharedSection.Mode.LOCKED,
            text="<p>Example institution-wide statement. Replace it with your approved wording in the admin.</p>",
        )
        SharedSection.objects.create(
            name="Example college writing support",
            college=college,
            section_key="additional_policies",
            mode=SharedSection.Mode.LOCKED,
            text="<h3>Writing support</h3><p>Example college text shown on every syllabus in the college.</p>",
        )
        SharedSection.objects.create(
            name="Example English attendance starter",
            department=english,
            section_key="attendance",
            mode=SharedSection.Mode.EDITABLE,
            text="<p>Example department starting text. Faculty can change it.</p>",
        )
        self.stdout.write("Created an example college, two departments and three shared sections.")
