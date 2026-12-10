from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from integrations.sis import columns

from . import richtext
from .models import (
    AccessGrant,
    FacultyProfile,
    Section,
    SharedSection,
    SiteSettings,
    TemplateSection,
    Term,
    term_sort_key,
)
from .pdfcheck import is_pdf

ROWS = {
    TemplateSection.Kind.TEXT: 8,
    TemplateSection.Kind.LIST: 6,
    TemplateSection.Kind.MATERIALS: 5,
    TemplateSection.Kind.GRADING: 6,
    TemplateSection.Kind.POLICY: 8,
}


class SectionAnswerForm(forms.Form):
    """One template section per step. Blank answers are allowed while drafting;
    required sections are checked when the syllabus is submitted."""

    answer = forms.CharField(required=False, strip=True)

    def __init__(self, *args, template_section: TemplateSection, **kwargs):
        super().__init__(*args, **kwargs)
        self.template_section = template_section
        field = self.fields["answer"]
        field.label = template_section.title
        field.help_text = template_section.help_text
        attrs = {
            "rows": ROWS.get(template_section.kind, 8),
            "aria-describedby": "id_answer_helptext",
            **({"aria-required": "true"} if template_section.required else {}),
        }
        if template_section.formatted:
            attrs["data-rich"] = "true"
        field.widget = forms.Textarea(attrs=attrs)
        if template_section.formatted and "answer" in self.initial:
            self.initial["answer"] = richtext.to_html(self.initial["answer"])

    def clean_answer(self):
        value = self.cleaned_data["answer"]
        if self.template_section.formatted:
            value = richtext.clean(value)
            return "" if richtext.is_blank(value) else value
        return value


def check_one_class(sections):
    """Sections one syllabus can cover: the same term, and the same course unless
    they are cross-listed (every section has the same cross-list group)."""
    if len({s.term_id for s in sections}) > 1:
        raise forms.ValidationError("All sections must be in the same term.")
    if len({s.course_id for s in sections}) > 1:
        groups = {s.crosslist_group for s in sections}
        if len(groups) != 1 or "" in groups:
            raise forms.ValidationError(
                "All sections must be the same course, or cross-listed with each other "
                "(the same cross-list group in the schedule data)."
            )
    return sections


class SectionChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, s):
        extra = ", ".join(v for v in (s.meeting_times, s.modality) if v)
        label = SiteSettings.section_label()
        return f"{s.course.subject} {s.course.number}-{s.section_number}, {s.term.name} ({label} {s.crn})" + (
            f": {extra}" if extra else ""
        )


class StartSyllabusForm(forms.Form):
    """Pick sections, then a starting point: the template, or one of the instructor's own earlier syllabi.

    start_from is "blank" (the template), "previous" (the most recent earlier
    syllabus for the same course) or the uuid of one of the user's syllabi.
    When the user has no syllabi yet the field is removed, so the form offers
    only the template.
    """

    BLANK = "blank"
    PREVIOUS = "previous"

    sections = SectionChoiceField(
        queryset=Section.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        label="Sections this syllabus covers",
        help_text="Pick one section, or several identical sections of the same course in the same term "
        "(or of cross-listed courses).",
        error_messages={"required": "Pick at least one section."},
    )

    start_from = forms.ChoiceField(
        required=False,
        label="Start from",
        help_text="Copy one of your earlier syllabi, from any course, or start fresh from the template. "
        "A copy from a different course takes its description and learning outcomes from the new course.",
    )

    def __init__(self, *args, queryset, prior=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sections"].queryset = queryset
        self.prior = {str(s.uuid): s for s in (prior if prior is not None else [])}
        if not self.prior:
            del self.fields["start_from"]
            return
        # Courses with sections waiting for a syllabus come first: those are the likeliest copies.
        waiting = list(dict.fromkeys(queryset.values_list("course_id", flat=True)))
        groups: dict[int, list] = {}
        for s in self.prior.values():
            groups.setdefault(s.course_id, []).append(s)
        order = sorted(groups, key=lambda c: (c not in waiting, waiting.index(c) if c in waiting else 0))
        choices: list = [(self.BLANK, "The template (start fresh)")]
        if any(c in waiting for c in groups):
            choices.append((self.PREVIOUS, "My most recent syllabus for the same course"))
            self.fields["start_from"].initial = self.PREVIOUS
        else:
            self.fields["start_from"].initial = self.BLANK
        for course_id in order:
            items = sorted(groups[course_id], key=lambda s: term_sort_key(s.term), reverse=True)
            c = items[0].course
            choices.append((f"{c.subject} {c.number}: {c.title}", [(str(s.uuid), self._label(s)) for s in items]))
        self.fields["start_from"].choices = choices

    @staticmethod
    def _label(s) -> str:
        numbers = ", ".join(sec.section_number for sec in s.sections.all())
        label = f"{s.course.subject} {s.course.number}, {s.term.name}"
        if numbers:
            label += f", section{'s' if ',' in numbers else ''} {numbers}"
        return f"{label} ({s.get_status_display().lower()})"

    def clean_start_from(self):
        value = self.cleaned_data.get("start_from") or self.PREVIOUS
        return self.prior.get(value, value)

    def clean_sections(self):
        return check_one_class(self.cleaned_data["sections"])


class CopyForwardForm(forms.Form):
    sections = SectionChoiceField(
        queryset=Section.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        label="Sections the copy covers",
        help_text="Pick one section, or several identical sections in the same term.",
        error_messages={"required": "Pick at least one section."},
    )

    def __init__(self, *args, queryset, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sections"].queryset = queryset

    def clean_sections(self):
        return check_one_class(self.cleaned_data["sections"])


class SharedSectionForm(forms.ModelForm):
    """Admin form: the section key is picked from the keys templates actually use."""

    section_key = forms.ChoiceField(label="Template section", help_text="The section this text goes into.")

    class Meta:
        model = SharedSection
        fields = ["name", "college", "department", "section_key", "mode", "text", "active"]
        widgets = {"text": forms.Textarea(attrs={"data-rich": "true", "rows": 12})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        titles: dict[str, str] = {}
        for key, title in TemplateSection.objects.order_by("order").values_list("key", "title"):
            titles.setdefault(key, title)
        current = self.instance.section_key if self.instance.pk else None
        if current and current not in titles:
            titles[current] = f"{current} (no longer in any template)"
        self.fields["section_key"].choices = [("", "Choose a section")] + [(k, f"{t} ({k})") for k, t in titles.items()]


class ScheduleImportForm(forms.Form):
    terms = forms.FileField(label="terms.csv", help_text=columns.summary("terms.csv"))
    sections = forms.FileField(label="sections.csv", help_text=columns.summary("sections.csv"))
    allow_drop = forms.BooleanField(
        label="Mark missing sections as no longer listed, even if many are missing",
        required=False,
        help_text="Leave this unticked unless the registrar really cancelled many sections. Without it, if "
        "sections.csv leaves out more than a fifth of a term's listed sections (or all of them), those "
        "sections are kept as they are and you see a warning.",
    )


class FacultyCVForm(forms.ModelForm):
    """The faculty member's own CV: structured sections, an optional PDF, and
    whether it is public. Every field is optional."""

    pdf_upload = forms.FileField(
        label="Upload a PDF of your CV",
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "application/pdf,.pdf"}),
    )
    pdf_accessible = forms.BooleanField(
        label="I have checked that this PDF is accessible and contains no private information",
        required=False,
    )
    remove_pdf = forms.BooleanField(label="Remove my current PDF", required=False)
    website = forms.URLField(
        label="Professional website",
        required=False,
        assume_scheme="https",
        help_text=FacultyProfile._meta.get_field("website").help_text,
    )

    class Meta:
        model = FacultyProfile
        fields = [
            "public",
            "show_email",
            "title",
            "department",
            "summary",
            "website",
            "education",
            "positions",
            "teaching",
            "scholarship",
            "service",
            "awards",
        ]
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 5}),
            **{f: forms.Textarea(attrs={"rows": 5}) for f, _ in FacultyProfile.LIST_SECTIONS},
        }

    def __init__(self, *args, max_mb: int = 5, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_mb = max_mb
        self.fields["pdf_upload"].help_text = f"Optional. PDF only, up to {max_mb} MB. Replaces any PDF already posted."

    def clean_pdf_upload(self):
        f = self.cleaned_data.get("pdf_upload")
        if not f:
            return None
        if f.size > self.max_mb * 1024 * 1024:
            raise forms.ValidationError(f"The PDF is larger than {self.max_mb} MB. Try saving a smaller copy.")
        data = f.read()
        if not f.name.lower().endswith(".pdf") or not is_pdf(data):
            raise forms.ValidationError("That file is not a PDF. Save your CV as a PDF and try again.")
        f.data = data
        return f

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("pdf_upload") and not cleaned.get("pdf_accessible"):
            self.add_error("pdf_accessible", "Confirm you have checked the PDF before uploading it.")
        if cleaned.get("pdf_upload") and cleaned.get("remove_pdf"):
            self.add_error("remove_pdf", "Choose either a new PDF or removing the current one, not both.")
        return cleaned


def find_person(value: str, active_only: bool = True):
    """An account by username or email (either, case ignored), or None if none or several match."""
    value = (value or "").strip()
    if not value:
        return None
    users = get_user_model().objects.all()
    if active_only:
        users = users.filter(is_active=True)
    found = list(users.filter(username__iexact=value)[:2])
    if not found:
        found = list(users.filter(email__iexact=value)[:2])
    return found[0] if len(found) == 1 else None


class PersonField(forms.CharField):
    """Someone's username or email address, turned into their account."""

    def __init__(self, active_only: bool = True, **kwargs):
        kwargs.setdefault("max_length", 254)
        self.active_only = active_only
        super().__init__(**kwargs)
        self.widget.attrs.update({"autocomplete": "off", "spellcheck": "false"})

    def clean(self, value):
        value = super().clean(value)
        if not value:
            return None
        person = find_person(value, self.active_only)
        if person is None and not self.active_only:
            raise forms.ValidationError(f"No account has the username or email “{value}”.")
        if person is None:
            raise forms.ValidationError(
                f"No one with the username or email “{value}” can sign in to Syllabrary yet. "
                "With campus sign-in, ask them to sign in once; otherwise ask an administrator to create "
                "an account for them."
            )
        return person


class ShareForm(forms.Form):
    """Give one person access to one syllabus."""

    person = PersonField(
        label="Their email address or username",
        help_text="They need to have signed in to Syllabrary at least once, or have an account an administrator made.",
    )
    level = forms.ChoiceField(
        label="What they can do",
        choices=AccessGrant.Level.choices,
        initial=AccessGrant.Level.EDIT,
        widget=forms.RadioSelect,
        help_text="Edit drafts suits a TA or anyone helping with the text: you still publish. "
        "Edit and publish suits a co-author you trust to publish too.",
    )
    expires = forms.DateField(
        label="Access ends",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Optional. They lose access after this day, for example the end of term.",
    )
    note = forms.CharField(
        label="Note", required=False, max_length=300, help_text="Optional, for example “TA for spring term”."
    )

    def clean_expires(self):
        value = self.cleaned_data.get("expires")
        if value and value < timezone.localdate():
            raise forms.ValidationError("Pick today or a later day.")
        return value


class ReassignForm(forms.Form):
    """Admin page: move syllabi from one person to another, for example when someone leaves."""

    from_person = PersonField(
        label="From (username or email)",
        active_only=False,
        help_text="Their account can already be turned off.",
    )
    to_person = PersonField(label="To (username or email)")
    term = forms.ModelChoiceField(
        queryset=Term.objects.all(),
        required=False,
        empty_label="Every term",
        help_text="Optional. Only move syllabi for this term.",
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("from_person") and cleaned.get("from_person") == cleaned.get("to_person"):
            raise forms.ValidationError("Pick two different people.")
        return cleaned


# --- Site settings (admin) ---------------------------------------------------

LOGO_MAX_BYTES = 1024 * 1024
LOGO_TYPES = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WebP"}


def sniff_image(data: bytes) -> str:
    """The image type of a logo upload from its first bytes, or '' if it isn't PNG, JPEG or WebP.

    SVG is refused on purpose: an SVG file can carry scripts.
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


class ColorInput(forms.TextInput):
    input_type = "color"


class SiteSettingsForm(forms.ModelForm):
    logo_upload = forms.FileField(
        label="Upload a logo",
        required=False,
        help_text="PNG, JPEG or WebP, up to 1 MB; about 40 pixels tall is shown in the header (upload a larger "
        "image, around 160 pixels tall, for sharp screens). An uploaded logo is used instead of the logo address. "
        "SVG files aren't accepted because they can contain scripts.",
        widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
    )
    remove_logo = forms.BooleanField(label="Remove the uploaded logo", required=False)

    class Meta:
        model = SiteSettings
        fields = [
            "institution_name",
            "site_title",
            "primary_color",
            "logo_url",
            "logo_alt_text",
            "favicon_url",
            "footer_text",
            "help_contact",
            "require_review",
            "faculty_cvs",
            "faculty_can_share",
            "cv_pdf_max_mb",
            "lms_setup_skipped",
        ]
        widgets = {"primary_color": ColorInput(attrs={"data-contrast-hint": "true"})}

    def clean_primary_color(self):
        return (self.cleaned_data.get("primary_color") or "").lower()

    def clean_logo_upload(self):
        upload = self.cleaned_data.get("logo_upload")
        if not upload:
            return None
        if upload.size > LOGO_MAX_BYTES:
            raise forms.ValidationError("The logo is larger than 1 MB. Save it smaller and upload it again.")
        data = upload.read()
        kind = sniff_image(data)
        if not kind:
            raise forms.ValidationError(
                "Upload a PNG, JPEG or WebP image. Other files, including SVG, aren't accepted."
            )
        return data, kind

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get("logo_upload")
        if upload:
            self.instance.logo_image, self.instance.logo_image_type = upload
            self.instance.logo_image_updated = timezone.now()
        elif cleaned.get("remove_logo"):
            self.instance.logo_image, self.instance.logo_image_type, self.instance.logo_image_updated = None, "", None
        return cleaned
