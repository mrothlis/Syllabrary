"""Create a neutral starter syllabus template that suits most colleges and universities.

It lists the sections most published syllabi carry. It holds no policy
wording from any institution or state: the institution policy sections
(academic integrity, accessibility, nondiscrimination and harassment) are
locked, so faculty can't edit them, and they show the text administrators add
under Shared syllabus text. Every syllabus then carries the same approved wording.

Change anything you like in the admin afterwards (Syllabus templates). Running
the command again only adds sections that are missing and keeps your edits;
--reset puts back the original titles, help text and settings. It never
removes sections you added.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from syllabrary.models import SyllabusTemplate, TemplateSection

K = TemplateSection.Kind
NAME = "Starter syllabus template"
SECTIONS = [
    (
        "course_info",
        "Course information",
        K.TEXT,
        "Anything students need about this offering beyond what the schedule shows (course code, title, term, "
        "meeting times and room come from the schedule automatically): prerequisites, the course website, "
        "lab or studio sessions, required field trips.",
    ),
    (
        "instructor_info",
        "Instructor information",
        K.TEXT,
        "How to reach you: office location, office hours (and whether they are in person or online), email or "
        "phone, and how quickly students can expect a reply. Add teaching assistants here too. Your name comes "
        "from the schedule.",
    ),
    (
        "description",
        "Course description",
        K.TEXT,
        "Starts with the catalog description when your institution provides it. Add what is specific to this "
        "offering: the themes, the approach, and what students will do.",
    ),
    (
        "learning_outcomes",
        "Learning outcomes",
        K.LIST,
        "One outcome per line: what students will be able to do by the end of the course. Start each with a "
        "measurable verb, for example 'Analyze', 'Compare', 'Design', 'Write'. Starts with the course's official "
        "outcomes when your institution provides them.",
    ),
    (
        "required_materials",
        "Required materials",
        K.TEXT,
        "Textbooks (title, author, edition, ISBN), free or open resources with links, software, equipment and "
        "supplies, and the approximate cost. Write 'None' if there are no required materials.",
    ),
    (
        "schedule",
        "Course schedule",
        K.TEXT,
        "A week-by-week or unit-by-unit outline of topics, readings, assignments and due dates, including exam "
        "dates. A table works well. Say whether the schedule may change and how students will hear about it.",
    ),
    (
        "grading",
        "Grading",
        K.GRADING,
        "One category per line with its weight, for example 'Exams: 40%'. Add your grading scale (for example "
        "'A: 90-100%') and your policy on late work and make-up work.",
    ),
    (
        "attendance",
        "Attendance and participation",
        K.TEXT,
        "What you expect for attendance and participation, how absences affect the grade, and what students "
        "should do if they must miss class.",
    ),
    (
        "academic_integrity",
        "Academic integrity",
        K.POLICY,
        "Your institution's academic integrity statement. Administrators: add the approved wording as "
        "institution-wide locked shared text (Shared syllabus text) and it appears on every syllabus.",
    ),
    (
        "accessibility",
        "Accessibility and disability services",
        K.POLICY,
        "How students request disability accommodations, and who to contact. Administrators: add the approved "
        "statement as institution-wide locked shared text.",
    ),
    (
        "title_ix",
        "Nondiscrimination and harassment",
        K.POLICY,
        "Your institution's nondiscrimination, harassment and sexual misconduct statement, with reporting options "
        "and contacts, including any statement the law requires where you are (in the United States, for "
        "example, Title IX). Administrators: add the approved statement as institution-wide locked shared text.",
    ),
    (
        "student_support",
        "Student support and mental health resources",
        K.POLICY,
        "Where students can get help: tutoring and writing centers, the library, counseling and mental health "
        "services, crisis lines, basic needs support. Administrators can add standard text as shared text; "
        "instructors can add course-specific resources.",
    ),
    (
        "ai_use",
        "Use of AI tools",
        K.TEXT,
        "Whether and how students may use generative AI tools in this course, for which tasks, and how they "
        "should acknowledge that use. Be specific: 'allowed for brainstorming, not for writing graded work'.",
    ),
    (
        "additional_policies",
        "Other course policies",
        K.POLICY,
        "Course, department or college policies not covered above, such as communication, technology "
        "requirements or lab safety. Shared text an administrator adds for a college or department appears here "
        "automatically.",
    ),
    (
        "syllabus_changes",
        "Changes to the syllabus",
        K.TEXT,
        "How you will tell students about changes to this syllabus or the schedule, for example 'announced in "
        "class and posted in the course site at least one week ahead'.",
    ),
]
REQUIRED = {"instructor_info", "schedule"}
# Institution policies: faculty can't edit these. Their text comes from shared sections.
LOCKED = {"academic_integrity", "accessibility", "title_ix"}


RESET_HELP = (
    "Overwrite the titles, help text and settings of the template's sections with the original ones, "
    "undoing edits made in the admin."
)


def install_template(name, description, sections, required, locked, make_default=True, reset=False):
    """Create a template from (key, title, kind, help_text) tuples, or add the sections it is missing.

    Sections that already exist keep any edits made in the admin, unless ``reset`` is true: then
    their titles, help text, order, required and locked go back to the originals. Sections added
    in the admin are never removed. Returns (template, created, added, updated).
    """
    template, created = SyllabusTemplate.objects.get_or_create(
        name=name, defaults={"description": description, "is_default": make_default}
    )
    existing = set(template.sections.values_list("key", flat=True))
    added = updated = 0
    for order, (key, title, kind, help_text) in enumerate(sections, start=1):
        values = {
            "title": title,
            "kind": kind,
            "help_text": help_text,
            "required": key in required,
            "locked": key in locked,
            "order": order * 10,
        }
        if key not in existing:
            TemplateSection.objects.create(template=template, key=key, **values)
            added += 1
        elif reset:
            section = TemplateSection.objects.get(template=template, key=key)
            if any(getattr(section, f) != v for f, v in values.items()):
                for f, v in values.items():
                    setattr(section, f, v)
                section.save()
                updated += 1
    return template, created, added, updated


def report(template, created, added, updated, reset) -> str:
    if created:
        return f"Created template '{template.name}' with {added} sections."
    msg = f"Template '{template.name}': added {added} missing section(s)"
    return msg + (f", put back the original wording of {updated}." if reset else "; edits made in the admin were kept.")


class Command(BaseCommand):
    help = (
        "Create the neutral starter syllabus template; a new one becomes the default. "
        "Run again, it only adds sections that are missing; --reset puts back the original wording."
    )

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help=RESET_HELP)

    @transaction.atomic  # one save of all sections, so published syllabi get one new version, not one per section
    def handle(self, *args, reset=False, **options):
        result = install_template(
            NAME,
            "Sections most published syllabi carry. Edit it to match your institution's requirements.",
            SECTIONS,
            REQUIRED,
            LOCKED,
            reset=reset,
        )
        self.stdout.write(self.style.SUCCESS(report(*result, reset)))
