"""Data model.

Course schedule data (terms, courses, sections, instructors) is copied in from
the student information system by an SIS adapter. Syllabus content is stored as
JSON keyed by template section, so institutions can change their templates
without database migrations.
"""

import re
import time
import uuid
from datetime import date, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property

from . import richtext


def validate_hex_color(value: str) -> None:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value or ""):
        raise ValidationError("Enter a color as #RRGGBB.")


def contrast_with_white(value: str) -> float:
    """WCAG contrast ratio between a #RRGGBB color and white."""

    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(value[i : i + 2], 16) for i in (1, 3, 5))
    luminance = 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
    return 1.05 / (luminance + 0.05)


def institution_label() -> str:
    """How institution-wide shared text is credited: the institution's name, if set."""
    return SiteSettings.load().institution_name or "your institution"


class SiteSettings(models.Model):
    """Institution branding. Only one row is used."""

    institution_name = models.CharField(max_length=200, default="Your Institution")
    site_title = models.CharField(max_length=200, default="Syllabus Library")
    logo_url = models.URLField(
        blank=True, help_text="Optional. The address of a logo hosted elsewhere, shown in the header."
    )
    logo_alt_text = models.CharField(
        max_length=200, blank=True, help_text="Required for accessibility when a logo is set."
    )
    # An uploaded logo (PNG, JPEG or WebP), kept in the database like CV PDFs so
    # installs need no shared file storage. It is used instead of logo_url.
    logo_image = models.BinaryField(null=True, blank=True, editable=False)
    logo_image_type = models.CharField(max_length=20, blank=True, editable=False)
    logo_image_updated = models.DateTimeField(null=True, blank=True, editable=False)
    favicon_url = models.URLField(
        "browser tab icon (favicon) address",
        blank=True,
        help_text="Optional. The address of your institution's own small icon (PNG, ICO or SVG) for browser tabs. "
        "Leave blank to use the Syllabrary icon.",
    )
    help_contact = models.CharField(
        "help contact",
        max_length=300,
        blank=True,
        help_text="Who faculty should contact for help signing in, for example an email address, a web address "
        "or 'the IT Service Desk, 555-0100'. Shown on the sign-in page.",
    )
    lms_setup_skipped = models.BooleanField(
        "LMS connection skipped",
        default=False,
        help_text="Set from the Get started page when this site won't connect to an LMS with LTI. "
        "Faculty can still paste each syllabus link into their courses.",
    )
    primary_color = models.CharField(
        max_length=7,
        default="#1d3c6e",
        validators=[validate_hex_color],
        help_text="Header color. White text is drawn on it, so pick a dark color (contrast 4.5:1 or more).",
    )
    footer_text = models.TextField(blank=True)
    require_review = models.BooleanField(
        default=False,
        help_text="If on, submitted syllabi wait for a reviewer to publish them in the admin.",
    )
    faculty_cvs = models.BooleanField(
        "faculty CVs",
        default=False,
        help_text="If on, faculty can post a CV (a simple form, a PDF, or both) on their public "
        "instructor page. Each person decides whether theirs is shown.",
    )
    show_instructor_emails = models.BooleanField(
        "show instructor emails publicly",
        default=False,
        help_text="If on, each instructor's email address from the schedule is shown on their syllabi, their "
        "instructor page and the 'not posted yet' page, and is filled into new 'Instructor information' "
        "sections. If off, an email is shown only when the instructor chooses to show it on their CV page.",
    )
    faculty_can_share = models.BooleanField(
        "faculty can share their syllabi",
        default=True,
        help_text="If on, instructors can give other people (a TA, a co-author) access to one of their own "
        "syllabi from its Sharing page. Administrators can always grant access in the admin.",
    )
    cv_pdf_max_mb = models.PositiveSmallIntegerField(
        "largest CV PDF (MB)",
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
        help_text="CV PDFs are stored in the database, so keep this small.",
    )
    section_id_label = models.CharField(
        "name for a section ID",
        max_length=40,
        default="CRN",
        help_text="What your institution calls the number that identifies one class section, as students see it: "
        "CRN (Banner), Class Nbr (PeopleSoft), Section ID, Course Section Code...",
    )
    section_id_help = models.CharField(
        "section ID explanation",
        max_length=300,
        blank=True,
        help_text="Optional. One sentence shown to students where they can search by it, e.g. "
        "'The 5-digit number in the class schedule.'",
    )

    class LMS(models.TextChoices):
        D2L = "d2l", "D2L Brightspace"
        CANVAS = "canvas", "Canvas"
        MOODLE = "moodle", "Moodle"
        BLACKBOARD = "blackboard", "Blackboard Learn Ultra"
        OTHER = "other", "Other, or more than one (show every LMS)"

    lms_name = models.CharField(
        "learning management system",
        max_length=20,
        choices=LMS.choices,
        default=LMS.OTHER,
        help_text="Faculty see the steps for adding a syllabus link in this LMS only.",
    )
    shared_text_pending = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        help_text="Set when shared or template text changed on too many syllabi to update at once; "
        "cleared by 'manage.py republish_shared_text'.",
    )

    class Meta:
        verbose_name = verbose_name_plural = "site settings"

    def __str__(self) -> str:
        return self.site_title

    def clean(self) -> None:
        if (self.logo_url or self.has_logo_image) and not self.logo_alt_text:
            raise ValidationError({"logo_alt_text": "Describe the logo for screen reader users."})
        color = self.primary_color or ""
        if re.fullmatch(r"#[0-9a-fA-F]{6}", color) and contrast_with_white(color) < 4.5:
            raise ValidationError(
                {
                    "primary_color": f"White text on {color} has a contrast of {contrast_with_white(color):.1f}:1; "
                    "WCAG needs at least 4.5:1. Choose a darker color."
                }
            )

    @classmethod
    def load(cls) -> "SiteSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def has_logo_image(self) -> bool:
        return bool(self.logo_image_type)

    @property
    def logo_src(self) -> str:
        """The header logo's address: the uploaded logo, else the logo URL, else ''."""
        if self.has_logo_image:
            version = int(self.logo_image_updated.timestamp()) if self.logo_image_updated else 0
            return f"{reverse('syllabrary:site_logo')}?v={version}"
        return self.logo_url

    @property
    def help_contact_link(self) -> str:
        """help_contact as a mailto: or web address when it is one, else ''."""
        value = self.help_contact.strip()
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            return f"mailto:{value}"
        if re.fullmatch(r"https?://\S+", value):
            return value
        return ""

    @property
    def is_unbranded(self) -> bool:
        """True while the institution name is still the placeholder."""
        return self.institution_name.strip() in ("", "Your Institution")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        _label_cache.clear()

    @classmethod
    def section_label(cls) -> str:
        """The section ID label, cached briefly so lists of sections don't each query it."""
        now = time.monotonic()
        if not _label_cache or _label_cache[1] < now:
            label = cls.objects.filter(pk=1).values_list("section_id_label", flat=True).first()
            _label_cache[:] = [label or "CRN", now + 60]
        return _label_cache[0]


_label_cache: list = []  # [label, expires]; cleared whenever site settings are saved


# --- Schedule data from the SIS ---------------------------------------------


def term_order(prefix: str = "") -> list:
    """Newest term first, for order_by: by start date (terms without one last), then by code.

    Term codes are compared as text only to break ties, because their format
    depends on the SIS: "202702" sorts fine as text, but "2027-SP" and
    "2027-FA" do not. Pass prefix="term" to order sections or syllabi.
    """
    p = f"{prefix}__" if prefix else ""
    return [F(f"{p}start_date").desc(nulls_last=True), f"-{p}code"]


def term_sort_key(term) -> tuple:
    """Sort key for terms already in memory, matching term_order() when used with reverse=True."""
    return (term.start_date is not None, term.start_date or date.min, term.code)


class Term(models.Model):
    code = models.CharField(
        max_length=20,
        unique=True,
        help_text="The SIS term code, e.g. 2027FA or 202708. Any text of letters, digits, - _ and . works.",
    )
    name = models.CharField(max_length=100)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = term_order()

    def __str__(self) -> str:
        return self.name

    @staticmethod
    def not_ended_q(prefix: str = "") -> models.Q:
        """Terms that have not ended yet (or have no end date), for filtering.

        ``prefix`` reaches the term through a relation, e.g. "term__".
        """
        return models.Q(**{f"{prefix}end_date__isnull": True}) | models.Q(
            **{f"{prefix}end_date__gte": timezone.localdate()}
        )

    @property
    def ended(self) -> bool:
        return self.end_date is not None and self.end_date < timezone.localdate()


class Course(models.Model):
    subject = models.CharField(max_length=10, help_text="Prefix, e.g. ENGL.")
    number = models.CharField(max_length=10)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, help_text="Catalog description.")
    description_checked = models.DateTimeField(
        null=True, blank=True, help_text="When the SIS description was last fetched."
    )
    learning_outcomes = models.TextField(
        blank=True,
        help_text="The course's official learning outcomes, one per line. New syllabi start with them.",
    )
    outcomes_checked = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the SIS learning outcomes were last fetched.",
    )

    class Meta:
        ordering = ["subject", "number"]
        constraints = [models.UniqueConstraint(fields=["subject", "number"], name="unique_course")]

    def __str__(self) -> str:
        return f"{self.subject} {self.number}: {self.title}"


class Instructor(models.Model):
    external_id = models.CharField(max_length=100, unique=True, help_text="SIS person ID.")
    name = models.CharField(max_length=200)
    email = models.EmailField(
        blank=True,
        help_text="Shown publicly only if 'Show instructor emails publicly' is on in Site settings, "
        "or the instructor chooses to show it on their CV page.",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="Linked login account, if any.",
    )
    # The instructor directory (the IT department's table of instructor ID, email and sign-in ID).
    DIRECTORY_LINKS = [
        ("", "Not matched yet"),
        ("id", "Matched by instructor ID"),
        ("email", "Matched by email"),
        ("name", "Matched by name"),
        ("manual", "Matched by an administrator"),
        ("none", "Not in the directory (set by an administrator)"),
    ]
    directory_person = models.ForeignKey(
        "DirectoryPerson",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="instructors",
        help_text="This instructor's row in the instructor directory, if one matched.",
    )
    directory_link = models.CharField(
        max_length=10,
        choices=DIRECTORY_LINKS,
        blank=True,
        default="",
        help_text="How the directory row was matched. 'Matched by an administrator' and 'Not in the "
        "directory' are never changed by a refresh.",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def get_absolute_url(self) -> str:
        return reverse("syllabrary:instructor", args=[self.pk])

    def public_email(self) -> str:
        """The email students may see: all instructors' when the site shows them, else only if the
        instructor chose to show theirs on their CV page."""
        if not self.email:
            return ""
        if SiteSettings.load().show_instructor_emails:
            return self.email
        profile = getattr(self, "profile", None)
        if profile and profile.show_email and self.public_profile():
            return self.email
        return ""

    def public_profile(self) -> "FacultyProfile | None":
        """This instructor's CV, if CVs are on and they chose to show it."""
        profile = getattr(self, "profile", None)
        if profile and profile.public and profile.has_content() and SiteSettings.load().faculty_cvs:
            return profile
        return None


class Section(models.Model):
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="sections")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="sections")
    crn = models.CharField(
        "section ID",
        max_length=20,
        help_text="The SIS's identifier for this section, unique within a term (Banner calls it a CRN). "
        "The label students see is set in Site settings.",
    )
    section_number = models.CharField(max_length=10)
    title = models.CharField(
        max_length=200,
        blank=True,
        help_text="This section's own title from the SIS. Shown when it differs from the course title, "
        "as in a topics course.",
    )
    crosslist_group = models.CharField(
        "cross-list group",
        max_length=50,
        blank=True,
        help_text="Sections in the same term with the same group are one class listed under several courses; "
        "one syllabus can cover them all.",
    )
    instructors = models.ManyToManyField(Instructor, blank=True, related_name="sections")
    meeting_times = models.CharField(max_length=300, blank=True)
    modality = models.CharField(max_length=100, blank=True, help_text="e.g. In person, Online.")
    credits = models.CharField(max_length=20, blank=True, help_text="Credit hours, e.g. 3 or 1-3.")
    location = models.CharField(max_length=200, blank=True, help_text="Building and room.")
    campus = models.CharField(max_length=100, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    listed = models.BooleanField(
        default=True, help_text="Still listed in the SIS. Cleared when a sync no longer finds it."
    )
    sis_changed = models.DateTimeField(
        null=True, blank=True, help_text="When a sync last found a change to times, room or instructors."
    )

    class Meta:
        ordering = ["term", "course", "section_number"]
        constraints = [models.UniqueConstraint(fields=["term", "crn"], name="unique_section_per_term")]
        indexes = [models.Index(fields=["term", "listed"], name="section_term_listed")]

    def __str__(self) -> str:
        label = SiteSettings.section_label()
        return (
            f"{self.course.subject} {self.course.number}-{self.section_number} ({self.term.code}, {label} {self.crn})"
        )

    @property
    def own_title(self) -> str:
        """The section title, only when it differs from the course title (e.g. a topics course)."""
        title = self.title.strip()
        return title if title and title != self.course.title.strip() else ""


# --- Templates ---------------------------------------------------------------


class SyllabusTemplate(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    is_default = models.BooleanField(default=False)

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            SyllabusTemplate.objects.exclude(pk=self.pk).update(is_default=False)

    @classmethod
    def default(cls) -> "SyllabusTemplate | None":
        return cls.objects.filter(is_default=True).first() or cls.objects.first()


class TemplateSection(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "Formatted text (headings, lists, links, tables)"
        LIST = "list", "List (one item per line)"
        MATERIALS = "materials", "Required materials (title and ISBN per line)"
        GRADING = "grading", "Grading (category and weight per line)"
        POLICY = "policy", "Institution policy statement (formatted text)"

    FORMATTED = {Kind.TEXT, Kind.POLICY}

    template = models.ForeignKey(SyllabusTemplate, on_delete=models.CASCADE, related_name="sections")
    key = models.SlugField(max_length=50, help_text="Stable identifier used to store answers.")
    title = models.CharField(max_length=200)
    help_text = models.TextField(blank=True, help_text="Guidance shown to faculty.")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.TEXT)
    required = models.BooleanField(default=True)
    locked = models.BooleanField(default=False, help_text="Faculty see the boilerplate but cannot edit it.")
    boilerplate = models.TextField(
        blank=True,
        help_text="The fixed text when locked. Plain text is fine; basic HTML (headings, lists, links, tables) "
        "is kept for formatted sections and anything else is removed.",
    )
    public = models.BooleanField(default=True, help_text="Shown on the public syllabus page.")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["template", "order", "pk"]
        constraints = [models.UniqueConstraint(fields=["template", "key"], name="unique_section_key")]

    def __str__(self) -> str:
        return self.title

    @property
    def formatted(self) -> bool:
        return self.kind in self.FORMATTED

    def render(self, value: str):
        """Show an answer or shared text as HTML for this kind of section."""
        return richtext.render(value) if self.formatted else richtext.render_lines(value)


# --- Shared sections -----------------------------------------------------------


class College(models.Model):
    """A college or school: a group of departments that can share syllabus text."""

    name = models.CharField(max_length=200, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "college or school"
        verbose_name_plural = "colleges and schools"

    def __str__(self) -> str:
        return self.name


class SharedSection(models.Model):
    """Reusable text an institution, college or department adds to one template
    section of every syllabus it covers, for example an accessibility statement.

    Locked text appears on every syllabus as-is, broadest first (institution,
    then college, then department), above the instructor's own text. Editable
    text is the starting point faculty can change; the most specific one wins.
    """

    class Mode(models.TextChoices):
        LOCKED = "locked", "Locked: shown on every syllabus, faculty can't change it"
        EDITABLE = "editable", "Editable: starting text faculty can change"

    name = models.CharField(max_length=200, help_text="For administrators, e.g. 'Nursing clinical attendance'.")
    college = models.ForeignKey(
        College,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="shared_sections",
        help_text="Applies to every department in this college or school.",
    )
    department = models.ForeignKey(
        "Department",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="shared_sections",
        help_text="Applies to this department's subjects. Leave both blank for the whole institution.",
    )
    section_key = models.SlugField(
        max_length=50,
        help_text="The template section this text goes into, by its key.",
    )
    mode = models.CharField(max_length=20, choices=Mode.choices, default=Mode.LOCKED)
    text = models.TextField(help_text="Headings, lists, links and tables are kept; other formatting is removed.")
    active = models.BooleanField(default=True, help_text="Turn off to stop using it without deleting it.")
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section_key", "college__name", "department__name", "name"]

    def __str__(self) -> str:
        return self.name

    @property
    def source(self) -> str:
        if self.department_id:
            return self.department.name
        if self.college_id:
            return self.college.name
        return institution_label()

    @property
    def level(self) -> int:
        """0 institution, 1 college, 2 department: broadest first."""
        return 2 if self.department_id else 1 if self.college_id else 0

    def clean(self) -> None:
        if self.college_id and self.department_id:
            raise ValidationError("Choose a college or a department, not both.")

    def save(self, *args, **kwargs):
        self.text = richtext.clean(self.text)
        super().save(*args, **kwargs)


class SharedTextIndex:
    """Every department and active shared section, loaded once (a few queries).

    ``for_course`` gives what Syllabus._shared needs for any course, so
    republishing thousands of syllabi doesn't query departments for each.
    A course's departments come from the department mapping (departments.py).
    """

    def __init__(self):
        from .departments import DepartmentMap

        self.map = DepartmentMap()
        self.shared = list(SharedSection.objects.filter(active=True).select_related("college", "department"))
        self._cache: dict[tuple, dict[str, list[SharedSection]]] = {}

    def for_subject(self, subject: str) -> dict[str, list[SharedSection]]:
        return self.for_course(subject, "")

    def for_course(self, subject: str, number: str = "") -> dict[str, list[SharedSection]]:
        found_in = self.map.departments_for(subject, number)
        departments = frozenset(d.pk for d in found_in)
        colleges = frozenset(d.college_id for d in found_in if d.college_id)
        key = (departments, colleges)
        if key not in self._cache:
            found = [
                b
                for b in self.shared
                if (not b.college_id and not b.department_id)
                or b.college_id in colleges
                or b.department_id in departments
            ]
            by_key: dict[str, list[SharedSection]] = {}
            for item in sorted(found, key=lambda b: (b.level, b.source, b.name)):
                by_key.setdefault(item.section_key, []).append(item)
            self._cache[key] = by_key
        return self._cache[key]


# --- Syllabi -----------------------------------------------------------------


class Syllabus(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted for review"
        PUBLISHED = "published", "Published"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="syllabi")
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="syllabi")
    sections = models.ManyToManyField(
        Section,
        related_name="syllabi",
        help_text="One syllabus may cover several identical sections; all are listed publicly.",
    )
    template = models.ForeignKey(SyllabusTemplate, on_delete=models.PROTECT)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="syllabi")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    content = models.JSONField(default=dict, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)
    copied_from = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="copies",
        help_text="The earlier syllabus this one started as a copy of.",
    )
    revision_submitted_at = models.DateTimeField(
        "changes submitted",
        null=True,
        blank=True,
        help_text="When the instructor submitted changes to a published syllabus for review.",
    )
    change_note = models.CharField(
        "note on the changes",
        max_length=500,
        blank=True,
        help_text="The instructor's note on submitted changes; it becomes the new version's note.",
    )

    class Meta:
        verbose_name_plural = "syllabi"
        ordering = [*term_order("term"), "course__subject", "course__number"]
        indexes = [models.Index(fields=["status", "term"], name="syllabus_status_term")]

    def __str__(self) -> str:
        return f"{self.course.subject} {self.course.number}, {self.term.name}"

    def get_absolute_url(self) -> str:
        return reverse("syllabrary:detail", args=[self.uuid])

    def courses(self) -> list[Course]:
        """Every course the covered sections belong to, this syllabus's own course first.

        More than one only for a cross-listed class (sections sharing a cross-list group).
        """
        others = Course.objects.filter(sections__in=self.sections.all()).exclude(pk=self.course_id).distinct()
        return [self.course, *others]

    def instructors(self) -> list["Instructor"]:
        """Everyone teaching any of the covered sections, each listed once.

        Uses prefetched sections and instructors when the caller loaded them
        (``prefetch_related("sections__instructors")``), so a list page does
        not run one query per syllabus.
        """
        if "sections" in getattr(self, "_prefetched_objects_cache", {}):
            found = {i.pk: i for s in self.sections.all() for i in s.instructors.all()}
            return sorted(found.values(), key=lambda i: (i.name, i.pk))
        return list(Instructor.objects.filter(sections__in=self.sections.all()).distinct().order_by("name"))

    def answer(self, template_section: TemplateSection) -> str:
        if template_section.locked:
            return template_section.boilerplate
        return self.content.get(template_section.key, "")

    # Shared sections ---------------------------------------------------------

    @cached_property
    def _shared(self) -> dict[str, list[SharedSection]]:
        """Active shared sections that apply to this course, broadest first, by key."""
        return SharedTextIndex().for_course(self.course.subject, self.course.number)

    def use_shared_text(self, index: "SharedTextIndex") -> None:
        """Take shared text from an index loaded once, when handling many syllabi together."""
        self.__dict__["_shared"] = index.for_course(self.course.subject, self.course.number)

    def locked_shared(self, template_section: TemplateSection) -> list[SharedSection]:
        return [b for b in self._shared.get(template_section.key, []) if b.mode == SharedSection.Mode.LOCKED]

    # Template section keys that start with the course's catalog text from the SIS.
    CATALOG_FIELDS = {"description": "description", "learning_outcomes": "learning_outcomes"}

    def catalog_text(self, key: str) -> str:
        field = self.CATALOG_FIELDS.get(key)
        return getattr(self.course, field) if field else ""

    def starting_text(self, template_section: TemplateSection) -> str:
        """The most specific editable shared text for a section, else the course's catalog text, if any."""
        editable = [b for b in self._shared.get(template_section.key, []) if b.mode == SharedSection.Mode.EDITABLE]
        return editable[-1].text if editable else self.catalog_text(template_section.key)

    def apply_starting_text(self) -> None:
        """Fill sections the instructor has never touched with editable shared text."""
        for s in self.template.sections.all():
            if not s.locked and s.key not in self.content:
                text = self.starting_text(s)
                if text:
                    self.content[s.key] = text

    def raw_parts(self, template_section: TemplateSection, content: dict | None = None) -> list[dict]:
        """A section's text before rendering: institution, college and department text, then the instructor's.

        Each part is {"source": str or None, "text": str, "formatted": bool};
        source is None for the instructor's own text. This is what a published
        version keeps, so an archived version shows exactly what was public.
        """
        content = self.content if content is None else content
        result = []
        s = template_section
        if s.locked and not richtext.is_blank(s.boilerplate):
            result.append({"source": institution_label(), "text": s.boilerplate, "formatted": s.formatted})
        for b in self.locked_shared(s):
            result.append({"source": b.source, "text": b.text, "formatted": True})
        if not s.locked:
            own = content.get(s.key, "")
            if not richtext.is_blank(own):
                result.append({"source": None, "text": own, "formatted": s.formatted})
        return result

    def parts(self, template_section: TemplateSection) -> list[dict]:
        """What a section shows now (the working copy), ready for a template.

        Each part is {"source": str or None, "html": SafeString}.
        """
        return [render_part(p) for p in self.raw_parts(template_section)]

    def is_filled(self, template_section: TemplateSection) -> bool:
        return bool(self.parts(template_section))

    def missing_required(self) -> list[TemplateSection]:
        return [s for s in self.template.sections.all() if s.required and not s.locked and not self.is_filled(s)]

    # Published versions --------------------------------------------------------

    def snapshot(self, content: dict | None = None) -> list[dict]:
        """Every template section with its text, as a published version stores it."""
        return [
            {
                "key": s.key,
                "title": s.title,
                "kind": s.kind,
                "public": s.public,
                "required": s.required,
                "locked": s.locked,
                "parts": self.raw_parts(s, content),
            }
            for s in self.template.sections.all()
        ]

    def current_version(self) -> "SyllabusVersion | None":
        """The version the public sees. Syllabi published before versions existed get one now."""
        version = self.versions.order_by("-number").first()
        if version is None and self.status == self.Status.PUBLISHED:
            version = SyllabusVersion.objects.create(
                syllabus=self,
                number=1,
                published_at=self.published_at or timezone.now(),
                content=dict(self.content),
                blocks=self.snapshot(),
            )
        return version

    def has_unpublished_changes(self) -> bool:
        """True when the working copy differs from what is public."""
        if self.status != self.Status.PUBLISHED:
            return False
        current = self.current_version()
        return current is None or current.blocks != self.snapshot()

    def publish(self, note: str = "", by=None, content: dict | None = None) -> "SyllabusVersion | None":
        """Make the working copy (or the given content) public as a new version.

        Every earlier version stays public as an archive. Nothing new is
        stored when the text is the same as the current version.
        """
        content = dict(self.content if content is None else content)
        blocks = self.snapshot(content)
        current = (
            self.current_version()
            if self.status == self.Status.PUBLISHED
            else self.versions.order_by("-number").first()
        )
        version = None
        now = timezone.now()
        if current is None or current.blocks != blocks:
            version = SyllabusVersion.objects.create(
                syllabus=self,
                number=(current.number + 1) if current else 1,
                published_at=now,
                note=note.strip()[:500],
                content=content,
                blocks=blocks,
                published_by=by if getattr(by, "pk", None) else None,
            )
        self.status = self.Status.PUBLISHED
        if version:
            self.published_at = now
        self.revision_submitted_at = None
        self.change_note = ""
        self.save(update_fields=["status", "published_at", "revision_submitted_at", "change_note", "updated"])
        return version


def render_part(part: dict) -> dict:
    """A stored part ({"source", "text", "formatted"}) as {"source", "html"} for templates."""
    render = richtext.render if part.get("formatted") else richtext.render_lines
    return {"source": part.get("source"), "html": render(part.get("text", ""))}


class SyllabusVersion(models.Model):
    """One published version of a syllabus. Versions are never edited or
    deleted by the app, so the public can see whether and how a syllabus changed."""

    # PROTECT: a published version is part of the public archive. A syllabus
    # with versions can't be deleted; unpublish it instead.
    syllabus = models.ForeignKey(Syllabus, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    published_at = models.DateTimeField(default=timezone.now)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    note = models.CharField("what changed", max_length=500, blank=True)
    content = models.JSONField(default=dict, blank=True, help_text="The instructor's answers at the time.")
    blocks = models.JSONField(default=list, blank=True, help_text="Every section's text as it was published.")

    class Meta:
        ordering = ["syllabus", "-number"]
        constraints = [models.UniqueConstraint(fields=["syllabus", "number"], name="unique_version_number")]

    def __str__(self) -> str:
        return f"{self.syllabus}, version {self.number}"

    def get_absolute_url(self) -> str:
        return reverse("syllabrary:version", args=[self.syllabus.uuid, self.number])

    def rendered_blocks(self, include_private: bool = False) -> list[tuple[dict, list[dict]]]:
        """(section, parts) pairs for detail.html, from the stored text."""
        return [
            (b, [render_part(p) for p in b["parts"]])
            for b in self.blocks
            if b["parts"] and (b.get("public", True) or include_private)
        ]


# --- Faculty CVs (optional) --------------------------------------------------


class FacultyProfile(models.Model):
    """A CV that an instructor chooses to post on their public instructor page.

    Faculty fill in any of the structured sections, upload a PDF, or both.
    Nothing here is shown unless the site has CVs turned on and the instructor
    has ticked "public". The PDF is kept in the database so installs need no
    shared file storage.
    """

    # (field, heading) in display order; each holds one entry per line.
    LIST_SECTIONS = [
        ("education", "Education"),
        ("positions", "Academic and professional positions"),
        ("teaching", "Teaching areas"),
        ("scholarship", "Publications, presentations and creative work"),
        ("service", "Service and professional activity"),
        ("awards", "Honors and awards"),
    ]

    instructor = models.OneToOneField(Instructor, on_delete=models.CASCADE, related_name="profile")
    public = models.BooleanField(
        "show my CV publicly",
        default=False,
        help_text="Leave unticked to keep your CV private while you work on it.",
    )
    show_email = models.BooleanField(
        "show my email address on my page",
        default=False,
        help_text="Off unless you turn it on.",
    )
    title = models.CharField(
        "title or rank", max_length=200, blank=True, help_text="For example: Associate Professor of History."
    )
    department = models.CharField(max_length=200, blank=True)
    summary = models.TextField(
        "short biography", blank=True, help_text="A paragraph or two about your background and interests."
    )
    website = models.URLField(
        "professional website", blank=True, help_text="Optional. A department page, lab site or portfolio."
    )
    education = models.TextField(
        blank=True, help_text="One degree per line, e.g. PhD, History, State University, 2015."
    )
    positions = models.TextField(
        "academic and professional positions", blank=True, help_text="One position per line, most recent first."
    )
    teaching = models.TextField("teaching areas", blank=True, help_text="One per line.")
    scholarship = models.TextField(
        "publications, presentations and creative work",
        blank=True,
        help_text="One item per line, in the citation style of your field.",
    )
    service = models.TextField("service and professional activity", blank=True, help_text="One per line.")
    awards = models.TextField("honors and awards", blank=True, help_text="One per line.")

    pdf = models.BinaryField(null=True, blank=True, editable=False)
    pdf_name = models.CharField("PDF file name", max_length=255, blank=True, editable=False)
    pdf_size = models.PositiveIntegerField("PDF size (bytes)", default=0, editable=False)
    pdf_uploaded = models.DateTimeField("PDF uploaded", null=True, blank=True, editable=False)
    pdf_tagged = models.BooleanField(
        "PDF has accessibility tags",
        null=True,
        blank=True,
        editable=False,
        help_text="A quick automatic check at upload. It cannot confirm the PDF is fully accessible.",
    )
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "faculty CV"
        verbose_name_plural = "faculty CVs"
        ordering = ["instructor__name"]

    def __str__(self) -> str:
        return f"CV: {self.instructor.name}"

    def has_pdf(self) -> bool:
        return bool(self.pdf_size)

    def sections(self) -> list[tuple[str, list[str]]]:
        """Filled-in list sections as (heading, entries)."""
        out = []
        for field, heading in self.LIST_SECTIONS:
            lines = [ln.strip() for ln in getattr(self, field).splitlines() if ln.strip()]
            if lines:
                out.append((heading, lines))
        return out

    def has_content(self) -> bool:
        """True when there is anything to show besides the name: even a title alone counts."""
        return bool(
            self.title.strip()
            or self.department.strip()
            or self.website
            or self.summary.strip()
            or self.sections()
            or self.has_pdf()
        )

    def clear_pdf(self) -> None:
        self.pdf, self.pdf_name, self.pdf_size, self.pdf_uploaded, self.pdf_tagged = None, "", 0, None, None


# --- Departments (for the compliance dashboard) -----------------------------


class Department(models.Model):
    """A group of subjects, so chairs can follow syllabus posting for their own area.

    A course belongs to the department that lists its subject prefix, unless a
    :class:`CourseDepartment` moves that one course elsewhere. Administrators
    manage this on the Departments page (syllabrary/departments.py); the
    official department table or the SIS course catalog only fills gaps.
    """

    name = models.CharField(max_length=200, unique=True)
    subjects = models.CharField(
        max_length=2000,
        blank=True,
        help_text="Subject prefixes in this department, separated by commas, e.g. ENGL, COMM.",
    )
    sis_names = models.TextField(
        "names in the official table",
        blank=True,
        help_text="What the official department table or the SIS calls this department, one per line. New "
        "subjects it lists under these names are added here. Kept when you rename or merge departments.",
    )
    active = models.BooleanField(
        default=True,
        help_text="Retired departments keep their history but own no subjects, and new subjects never go to them.",
    )
    college = models.ForeignKey(
        College,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="departments",
        help_text="Optional. The college or school whose shared syllabus text also applies here.",
    )
    chairs = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="chaired_departments",
        help_text="These people can see the syllabus compliance dashboard for this department's subjects.",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def subject_list(self) -> list[str]:
        return sorted({s.strip().upper() for s in re.split(r"[,;\s]+", self.subjects) if s.strip()})

    def official_names(self) -> list[str]:
        return [n.strip() for n in (self.sis_names or "").splitlines() if n.strip()]

    def clean(self) -> None:
        if self.active and not self.subject_list() and not (self.pk and self.course_overrides.exists()):
            raise ValidationError({"subjects": "List at least one subject prefix."})

    def save(self, *args, **kwargs):
        self.subjects = ", ".join(self.subject_list())
        super().save(*args, **kwargs)


class CourseDepartment(models.Model):
    """One course that belongs to a different department from the rest of its subject.

    Kept by subject and number (not by course record), so it also applies to a
    course that is not in the schedule yet. ``set_by`` is the administrator who
    made it, or empty when the official department table did.
    """

    subject = models.CharField(max_length=10)
    number = models.CharField(max_length=10)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="course_overrides")
    set_by = models.CharField(max_length=150, blank=True, help_text="Who moved it ('' = the official table).")
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["subject", "number"]
        verbose_name = "course in another department"
        verbose_name_plural = "courses in another department"
        constraints = [models.UniqueConstraint(fields=["subject", "number"], name="unique_course_department")]

    def __str__(self) -> str:
        return f"{self.subject} {self.number} in {self.department}"

    def save(self, *args, **kwargs):
        self.subject = self.subject.strip().upper()
        self.number = self.number.strip().upper()
        super().save(*args, **kwargs)


class DepartmentRefresh(models.Model):
    """One read of the official department table (or the SIS course catalog), shown on the Departments page."""

    KEEP = 100
    KEEP_CHANGES = 300
    RUNNING, OK, WARNING, FAILED = "running", "ok", "warning", "failed"
    STATUS_CHOICES = [
        (RUNNING, "Running"),
        (OK, "Worked"),
        (WARNING, "Worked, with warnings"),
        (FAILED, "Failed"),
    ]
    STALE_AFTER_HOURS = 6

    started = models.DateTimeField(default=timezone.now, db_index=True)
    finished = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=RUNNING)
    source = models.CharField(max_length=40, blank=True)
    trigger = models.CharField(max_length=20, blank=True, help_text="sync_sis, sync_departments, upload or page.")
    username = models.CharField(max_length=150, blank=True)
    rows = models.PositiveIntegerField(default=0, help_text="Rows read from the source.")
    subjects_added = models.PositiveIntegerField(default=0)
    courses_added = models.PositiveIntegerField(default=0)
    new_departments = models.PositiveIntegerField(default=0)
    new_colleges = models.PositiveIntegerField(default=0)
    differs = models.PositiveIntegerField(default=0, help_text="Rows where an administrator's choice differs.")
    error = models.TextField(blank=True)
    warnings = models.JSONField(default=list, blank=True)
    changes = models.JSONField(default=list, blank=True)
    mapping = models.JSONField(
        default=list,
        blank=True,
        help_text="What the source said: [subject, course number, department, college] rows, for comparing.",
    )

    class Meta:
        ordering = ["-started", "-id"]
        verbose_name = "department table refresh"

    def __str__(self) -> str:
        return f"Department refresh {self.started:%Y-%m-%d %H:%M} ({self.get_status_display()})"

    @property
    def stopped(self) -> bool:
        return self.status == self.RUNNING and timezone.now() - self.started > timedelta(hours=self.STALE_AFTER_HOURS)

    @property
    def status_label(self) -> str:
        return "Did not finish" if self.stopped else self.get_status_display()

    @property
    def pill(self) -> str:
        if self.stopped or self.status == self.FAILED:
            return "none"
        return {self.OK: "published", self.WARNING: "submitted"}.get(self.status, "draft")


# --- Access for people other than the owner -------------------------------------


class AccessGrant(models.Model):
    """Lets someone other than a syllabus's owner work on syllabi.

    A grant covers one syllabus (a TA or co-author), every syllabus for a
    department's subjects (a department assistant, a chair), or every
    department in a college or school (a dean's office). Instructors of record
    never need one: anyone teaching a covered section can already edit.
    Grants can end on a date and can be removed at any time; every change is
    recorded in the audit trail.
    """

    class Level(models.TextChoices):
        EDIT = "edit", "Edit drafts"
        PUBLISH = "publish", "Edit and publish"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="access_grants", verbose_name="person"
    )
    syllabus = models.ForeignKey(
        Syllabus,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="access_grants",
        help_text="One syllabus, for example for a TA or co-author.",
    )
    department = models.ForeignKey(
        Department,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="access_grants",
        help_text="Every syllabus for this department's subjects, for example for a department assistant.",
    )
    college = models.ForeignKey(
        College,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="access_grants",
        verbose_name="college or school",
        help_text="Every syllabus in every department of this college or school.",
    )
    level = models.CharField(
        max_length=20,
        choices=Level.choices,
        default=Level.EDIT,
        help_text="Edit drafts: can change the text, but publishing stays with the instructor. "
        "Edit and publish: can also publish; for a department or college this includes approving "
        "syllabi that wait for review.",
    )
    expires = models.DateField(
        "access ends",
        null=True,
        blank=True,
        help_text="Optional. Access stops after this day. Leave blank to keep it until removed.",
    )
    note = models.CharField(max_length=300, blank=True, help_text="Optional. Why, for example 'TA, spring term'.")
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["user__username", "pk"]
        verbose_name = "access grant"

    def __str__(self) -> str:
        return f"{self.user.get_username()}: {self.get_level_display().lower()}, {self.scope}"

    @property
    def scope(self) -> str:
        if self.syllabus_id:
            return str(self.syllabus)
        if self.department_id:
            return f"all of {self.department.name}"
        if self.college_id:
            return f"all of {self.college.name}"
        return "nothing"

    @property
    def active(self) -> bool:
        return self.expires is None or self.expires >= timezone.localdate()

    def clean(self) -> None:
        if sum(bool(x) for x in (self.syllabus_id, self.department_id, self.college_id)) != 1:
            raise ValidationError("Choose exactly one of: a syllabus, a department, or a college or school.")

    @classmethod
    def active_for(cls, user) -> "models.QuerySet[AccessGrant]":
        if not getattr(user, "is_authenticated", False):
            return cls.objects.none()
        today = timezone.localdate()
        return cls.objects.filter(user=user).filter(models.Q(expires__isnull=True) | models.Q(expires__gte=today))


class LoginThrottle(models.Model):
    """Failed sign-ins for one username or one network address (see syllabrary/login_throttle.py).

    Kept in the database, so every web worker and every restart sees the same
    counts. The key is a hash: the username or address itself is not stored.
    """

    key = models.CharField(max_length=80, unique=True)
    failures = models.PositiveIntegerField(default=0, help_text="Failures since the last pause.")
    lockouts = models.PositiveIntegerField(default=0, help_text="Pauses so far; each one is longer.")
    locked_until = models.DateTimeField(null=True, blank=True)
    updated = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        verbose_name = "sign-in throttle"


class AuditChainHead(models.Model):
    """One row holding the newest audit event's hash, locked while an event is
    added so events from several server processes form a single chain."""

    last_hash = models.CharField(max_length=64, blank=True)

    class Meta:
        verbose_name = "audit chain head"


class AuditEvent(models.Model):
    """One line of the audit trail, kept in the database for administrators.

    Rows are only ever added. The app refuses to change or delete them (old
    rows are removed only by ``manage.py prune_audit_log``, which records that
    it ran), and each row carries a hash of its own content and of the row
    before it, so ``manage.py verify_audit_log`` can tell if anyone edited or
    removed rows directly in the database.
    """

    time = models.DateTimeField(default=timezone.now, db_index=True)
    event = models.CharField(max_length=60, db_index=True)
    username = models.CharField(max_length=150, blank=True, db_index=True, help_text="Who did it ('' = the system).")
    ip = models.CharField("IP address", max_length=64, blank=True)
    object_type = models.CharField(max_length=60, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    object_repr = models.CharField("object", max_length=300, blank=True)
    details = models.JSONField(default=dict, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True, editable=False)
    hash = models.CharField(max_length=64, blank=True, editable=False)

    class Meta:
        ordering = ["-time", "-id"]
        verbose_name = "audit event"

    def __str__(self) -> str:
        return f"{self.time:%Y-%m-%d %H:%M:%S} {self.event} {self.username or '-'}"

    def canonical(self) -> str:
        import json

        return json.dumps(
            [
                self.time.isoformat(),
                self.event,
                self.username,
                self.ip,
                self.object_type,
                self.object_id,
                self.object_repr,
                self.details,
                self.prev_hash,
            ],
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )

    def compute_hash(self) -> str:
        import hashlib

        return hashlib.sha256(self.canonical().encode("utf-8")).hexdigest()

    def save(self, *args, **kwargs):
        if self.pk is not None and AuditEvent.objects.filter(pk=self.pk).exists():
            raise ValidationError("Audit events can't be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Audit events can't be deleted (see manage.py prune_audit_log).")


class ScheduleSyncRun(models.Model):
    """One run of a schedule sync, a Banner download, or a CSV upload.

    Shown on the Schedule sync page, so administrators can see when the
    schedule last came in, whether it worked, and what changed, without
    reading server logs. Only the newest KEEP runs are kept.
    """

    KEEP = 200
    # How many section changes one run keeps for the page; the counts are always complete.
    KEEP_CHANGES = 300

    SYNC, DOWNLOAD, UPLOAD = "sync", "download", "upload"
    KIND_CHOICES = [
        (SYNC, "Automatic sync"),
        (DOWNLOAD, "Banner download"),
        (UPLOAD, "Manual upload"),
    ]
    RUNNING, OK, WARNING, FAILED = "running", "ok", "warning", "failed"
    STATUS_CHOICES = [
        (RUNNING, "Running"),
        (OK, "Worked"),
        (WARNING, "Worked, with warnings"),
        (FAILED, "Failed"),
    ]
    # A run still marked running after this long stopped without saying so (killed, server restarted).
    STALE_AFTER_HOURS = 12

    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=SYNC)
    adapter = models.CharField(max_length=40, blank=True, help_text="The SIS adapter used.")
    started = models.DateTimeField(default=timezone.now, db_index=True)
    finished = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=RUNNING)
    username = models.CharField(max_length=150, blank=True, help_text="Who uploaded ('' = the server).")
    terms = models.JSONField(default=list, blank=True, help_text="The term codes this run covered.")
    sections = models.PositiveIntegerField(default=0)
    new = models.PositiveIntegerField(default=0)
    changed = models.PositiveIntegerField(default=0)
    dropped = models.PositiveIntegerField(default=0)
    held_back = models.PositiveIntegerField(default=0)
    reassigned = models.PositiveIntegerField(default=0)
    refresh_status = models.CharField(
        max_length=10,
        blank=True,
        help_text="For Banner with a saved copy: whether the copy was refreshed first ('' = not tried).",
    )
    refresh_note = models.TextField(blank=True)
    error = models.TextField(blank=True)
    warnings = models.JSONField(default=list, blank=True)
    changes = models.JSONField(default=list, blank=True, help_text="The sections that were new, changed or dropped.")

    class Meta:
        ordering = ["-started", "-id"]
        verbose_name = "schedule sync run"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.started:%Y-%m-%d %H:%M} ({self.get_status_display()})"

    @property
    def stopped(self) -> bool:
        """Still marked running long after any sync would have finished."""
        return self.status == self.RUNNING and timezone.now() - self.started > timedelta(hours=self.STALE_AFTER_HOURS)

    @property
    def status_label(self) -> str:
        return "Did not finish" if self.stopped else self.get_status_display()

    @property
    def ok(self) -> bool:
        return self.status in (self.OK, self.WARNING)

    @property
    def pill(self) -> str:
        """The status pill color on the Schedule sync page."""
        if self.stopped or self.status == self.FAILED:
            return "none"
        return {self.OK: "published", self.WARNING: "submitted"}.get(self.status, "draft")

    @property
    def duration(self):
        return self.finished - self.started if self.finished else None

    @property
    def duration_text(self) -> str:
        if not self.finished:
            return ""
        seconds = int((self.finished - self.started).total_seconds())
        if seconds < 60:
            return "under a minute"
        minutes = round(seconds / 60)
        if minutes < 120:
            return f"{minutes} minute{'s' if minutes != 1 else ''}"
        return f"{minutes // 60} hours {minutes % 60} minutes"

    @property
    def more_changes(self) -> int:
        """Changes counted but not kept in the list."""
        return max(0, self.new + self.changed + self.dropped - len(self.changes))


class Heartbeat(models.Model):
    """When a job that runs outside the web app last reported in.

    ``backup`` is written by ``manage.py record_backup`` (the bundled backup
    commands run it), ``health_check`` by ``check_health``, and
    ``audit_verified`` when ``check_health`` last checked the audit trail,
    ``update`` by ``manage.py record_update`` (the Sunday ``update --auto`` job
    runs it; ``detail`` holds what it found and did, as JSON).
    """

    BACKUP, HEALTH_CHECK, AUDIT_VERIFIED, UPDATE = "backup", "health_check", "audit_verified", "update"
    # The offsite copy of the newest backup, and the scheduled restore test
    # (syllabrary.sh verify-backup), both via manage.py record_backup.
    BACKUP_OFFSITE, BACKUP_VERIFIED = "backup_offsite", "backup_verified"

    key = models.CharField(max_length=40, unique=True)
    last = models.DateTimeField(default=timezone.now)
    ok = models.BooleanField(default=True)
    detail = models.CharField(max_length=500, blank=True)

    def __str__(self) -> str:
        return f"{self.key} {self.last:%Y-%m-%d %H:%M}"

    @classmethod
    def beat(cls, key: str, ok: bool = True, detail: str = "") -> "Heartbeat":
        row, _ = cls.objects.update_or_create(
            key=key, defaults={"last": timezone.now(), "ok": ok, "detail": detail[:500]}
        )
        return row

    @classmethod
    def get(cls, key: str) -> "Heartbeat | None":
        return cls.objects.filter(key=key).first()


class HealthAlert(models.Model):
    """A problem ``check_health`` found, so each one is emailed once (and again
    every ALERT_REPEAT_HOURS while it lasts), and a note goes out when it is fixed."""

    key = models.CharField(max_length=60, unique=True)
    title = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    last_sent = models.DateTimeField(null=True, blank=True)
    active = models.BooleanField(default=True)
    resolved = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-active", "-last_seen"]
        verbose_name = "health alert"

    def __str__(self) -> str:
        return self.title


class TermChecklistItem(models.Model):
    """A step of the "Start a new term" checklist that an administrator marked done."""

    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="checklist_items")
    key = models.CharField(max_length=40)
    done_by = models.CharField(max_length=150, blank=True)
    done_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["term", "key"], name="unique_term_checklist_item")]


class DirectoryPerson(models.Model):
    """One row of the instructor directory: the IT department's authoritative table of instructors.

    Refreshed with the schedule sync from the source in INSTRUCTOR_DIRECTORY_SOURCE
    (a CSV or JSON file or URL, or a read-only database view). Rows that leave
    the directory are marked inactive, not deleted, so links and history stay.
    See docs/instructor-directory.md.
    """

    institution_id = models.CharField(
        "instructor ID", max_length=100, unique=True, help_text="The person's ID in the student information system."
    )
    email = models.EmailField(blank=True)
    sso_id = models.CharField(
        "sign-in ID",
        max_length=255,
        blank=True,
        db_index=True,
        help_text="The value single sign-on sends for this person (see INSTRUCTOR_DIRECTORY_SSO_VALUE).",
    )
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    name = models.CharField(max_length=200, blank=True, help_text="The name as the directory gives it.")
    active = models.BooleanField(default=True, help_text="Off when the person is no longer in the directory.")
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(default=timezone.now, help_text="When the directory last changed this row.")

    class Meta:
        ordering = ["last_name", "first_name", "institution_id"]
        verbose_name = "instructor directory entry"
        verbose_name_plural = "instructor directory"

    def __str__(self) -> str:
        return f"{self.display_name()} ({self.institution_id})"

    def display_name(self) -> str:
        return self.name or " ".join(p for p in (self.first_name, self.last_name) if p) or self.institution_id


class DirectoryRefresh(models.Model):
    """One refresh of the instructor directory, shown on the Schedule sync and Instructor directory pages."""

    KEEP = 100
    KEEP_CHANGES = 300
    RUNNING, OK, WARNING, FAILED = "running", "ok", "warning", "failed"
    STATUS_CHOICES = [
        (RUNNING, "Running"),
        (OK, "Worked"),
        (WARNING, "Worked, with warnings"),
        (FAILED, "Failed"),
    ]
    STALE_AFTER_HOURS = 6

    started = models.DateTimeField(default=timezone.now, db_index=True)
    finished = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=RUNNING)
    source = models.CharField(max_length=40, blank=True)
    trigger = models.CharField(max_length=20, blank=True, help_text="sync_sis, sync_directory or page.")
    username = models.CharField(max_length=150, blank=True)
    rows = models.PositiveIntegerField(default=0, help_text="Rows read from the source.")
    added = models.PositiveIntegerField(default=0)
    changed = models.PositiveIntegerField(default=0)
    deactivated = models.PositiveIntegerField(default=0)
    linked = models.PositiveIntegerField(default=0, help_text="Instructors newly matched to a directory row.")
    emails_updated = models.PositiveIntegerField(default=0)
    unmatched = models.PositiveIntegerField(default=0)
    ambiguous = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    warnings = models.JSONField(default=list, blank=True)
    changes = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-started", "-id"]
        verbose_name = "instructor directory refresh"

    def __str__(self) -> str:
        return f"Directory refresh {self.started:%Y-%m-%d %H:%M} ({self.get_status_display()})"

    @property
    def stopped(self) -> bool:
        return self.status == self.RUNNING and timezone.now() - self.started > timedelta(hours=self.STALE_AFTER_HOURS)

    @property
    def status_label(self) -> str:
        return "Did not finish" if self.stopped else self.get_status_display()

    @property
    def pill(self) -> str:
        if self.stopped or self.status == self.FAILED:
            return "none"
        return {self.OK: "published", self.WARNING: "submitted"}.get(self.status, "draft")


class ConnectionSetting(models.Model):
    """A connection setting an administrator changed on the Connections page.

    Each row overrides the server setting (environment variable) of the same
    name. Only settings listed in ``syllabrary.connection_settings`` can be
    stored here, and never a password, key or other secret: those stay in the
    server settings. Removing a row goes back to the server setting.
    """

    name = models.CharField(max_length=100, unique=True)
    value = models.JSONField()
    changed_by = models.CharField(max_length=150, blank=True)
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["name"]
        verbose_name = "connection setting"
        permissions = [
            ("manage_connections", "Can see and manage connections (schedule sync, sign-in, LMS, email, jobs)"),
        ]

    def __str__(self) -> str:
        return self.name


class TwoFactorDevice(models.Model):
    """A person's authenticator app, for two-factor sign-in (syllabrary/two_factor.py).

    A row is only written once the person types a first code, which proves the
    app is set up (``confirmed``); until then the new key waits in their session. Recovery codes are stored only as password hashes. Deleting
    this row resets two-factor sign-in for the person (``manage.py
    reset_two_factor`` does the same)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="two_factor")
    secret = models.CharField(max_length=64)
    created = models.DateTimeField(default=timezone.now)
    confirmed = models.DateTimeField(null=True, blank=True)
    last_step = models.BigIntegerField(default=-1, help_text="The last code's time step, so no code works twice.")
    last_used = models.DateTimeField(null=True, blank=True)
    recovery_codes = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "two-factor sign-in"
        verbose_name_plural = "two-factor sign-in"

    def __str__(self) -> str:
        return f"Two-factor sign-in for {self.user}"

    @property
    def recovery_codes_left(self) -> int:
        return len(self.recovery_codes or [])
