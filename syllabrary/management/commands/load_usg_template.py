"""University System of Georgia example: a template covering the minimum public syllabus elements
listed in USG Academic & Student Affairs Handbook 2.8.1, plus optional sections
most published syllabi also carry (instructor information, use of AI,
accessibility, Title IX, a course schedule).

Course prefix, number, title and term come from the SIS and are not template
sections. Check this list against the current handbook text before relying on
it: https://www.usg.edu/academic_affairs_handbook/section2/C757

This is an optional example for USG institutions. Most installs should use
load_starter_template, the neutral starter.

No institutional policy wording is included. The institution policy sections
(academic integrity, accessibility, Title IX) are locked: faculty can't edit
them, and they show the text administrators add under Shared syllabus text, so
every syllabus carries the same approved wording automatically.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from syllabrary.models import TemplateSection

from .load_starter_template import RESET_HELP, install_template, report

K = TemplateSection.Kind
SECTIONS = [
    (
        "description",
        "Course description",
        K.TEXT,
        "Prefilled from the catalog. Add prerequisites and anything specific to this offering.",
    ),
    (
        "instructor_info",
        "Instructor information",
        K.TEXT,
        "Office, office hours, phone, and how and how quickly students can expect a reply. "
        "Your name comes from the schedule.",
    ),
    (
        "learning_outcomes",
        "Learning outcomes",
        K.LIST,
        "Prefilled with the course's learning outcomes when the SIS or an administrator provides them. "
        "One outcome per line. Start each with a measurable verb, for example 'Analyze', 'Compare', 'Write'.",
    ),
    (
        "required_materials",
        "Required materials",
        K.TEXT,
        "Textbooks (title, author, edition, ISBN), free or open resources with links, course packs, equipment "
        "and supplies, and any cost. Write 'None' if there are no required materials.",
    ),
    (
        "grading",
        "Grading",
        K.GRADING,
        "One category per line with its weight, for example 'Exams: 40%'. Add your letter-grade scale too, "
        "for example 'A: 90-100%'.",
    ),
    ("attendance", "Attendance policy", K.TEXT, "Your attendance expectations and how absences affect the grade."),
    (
        "ai_use",
        "Use of AI",
        K.TEXT,
        "Whether and how students may use generative AI tools in this course, and how to acknowledge that use.",
    ),
    (
        "academic_integrity",
        "Academic integrity",
        K.POLICY,
        "Your institution's academic integrity statement. Administrators: add the approved text as "
        "institution-wide locked shared text.",
    ),
    (
        "accessibility",
        "Accessibility and accommodations",
        K.POLICY,
        "How students request disability accommodations, and the accessibility of course tools. Administrators: "
        "add the approved statement as institution-wide locked shared text.",
    ),
    (
        "title_ix",
        "Title IX",
        K.POLICY,
        "Your institution's Title IX statement and contacts. Administrators: add the approved statement as "
        "institution-wide locked shared text.",
    ),
    (
        "core_impacts",
        "Core IMPACTS statement",
        K.POLICY,
        "Required only for courses in the USG Core IMPACTS curriculum. Leave blank otherwise.",
    ),
    (
        "additional_policies",
        "Additional policies",
        K.POLICY,
        "Course, department or college policies not covered above, such as late work, make-up exams and "
        "communication. Administrators: add shared text for a college or department in the admin (Shared syllabus text) "
        "and it appears here automatically.",
    ),
    (
        "schedule",
        "Course schedule",
        K.TEXT,
        "A week-by-week or unit-by-unit outline of topics, readings and due dates. Tables work well. "
        "Mark it tentative if dates may change.",
    ),
]
OPTIONAL = {"instructor_info", "ai_use", "accessibility", "title_ix", "core_impacts", "additional_policies"}
# Institution policies: faculty can't edit these. Their text comes from shared sections.
LOCKED = {"academic_integrity", "accessibility", "title_ix"}


class Command(BaseCommand):
    help = (
        "University System of Georgia example: create the USG ASH 2.8.1 template; a new one becomes the default. "
        "Run again, it only adds sections that are missing; --reset puts back the original wording."
    )

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help=RESET_HELP)

    @transaction.atomic  # one save of all sections, so published syllabi get one new version, not one per section
    def handle(self, *args, reset=False, **options):
        result = install_template(
            "USG ASH 2.8.1 starter",
            "Minimum public syllabus elements for USG institutions.",
            SECTIONS,
            {key for key, *_ in SECTIONS if key not in OPTIONAL},
            LOCKED,
            reset=reset,
        )
        self.stdout.write(self.style.SUCCESS(report(*result, reset)))
