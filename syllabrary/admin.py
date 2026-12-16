import csv

from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from . import access, admin_site, audit, versions
from .accounts import create_login
from .forms import SharedSectionForm, SiteSettingsForm
from .models import (
    AccessGrant,
    AuditEvent,
    College,
    Course,
    CourseDepartment,
    Department,
    DepartmentRefresh,
    DirectoryPerson,
    DirectoryRefresh,
    FacultyProfile,
    HealthAlert,
    Instructor,
    Section,
    SharedSection,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
    SyllabusVersion,
    TemplateSection,
    Term,
    TwoFactorDevice,
)


class SharedTextNoticeMixin:
    """Tell the administrator when a change to shared or template text was too big to
    republish while they waited, and how to finish it."""

    HOW = (
        "run this command on the server: python manage.py republish_shared_text "
        "(Docker install: sudo ./syllabrary.sh manage republish_shared_text; "
        "Linux service install: sudo syllabrary-manage republish_shared_text)."
    )

    def _notice(self, request, response):
        count = versions.take_deferred()
        if count:
            self.message_user(
                request,
                f"This change affects {count} published syllabi in current terms, too many to update while "
                f"you wait. They keep their old wording until someone {self.HOW}",
                messages.WARNING,
            )
        return response

    def changeform_view(self, request, *args, **kwargs):
        versions.take_deferred()
        return self._notice(request, super().changeform_view(request, *args, **kwargs))

    def delete_view(self, request, *args, **kwargs):
        versions.take_deferred()
        return self._notice(request, super().delete_view(request, *args, **kwargs))

    def changelist_view(self, request, *args, **kwargs):
        versions.take_deferred()
        response = self._notice(request, super().changelist_view(request, *args, **kwargs))
        if request.method == "GET" and SiteSettings.objects.filter(shared_text_pending__isnull=False).exists():
            self.message_user(
                request,
                "Some published syllabi still show older shared text. To update them, " + self.HOW,
                messages.WARNING,
            )
        return response


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    form = SiteSettingsForm
    readonly_fields = ["current_logo"]
    fieldsets = [
        ("Name", {"fields": ["institution_name", "site_title"]}),
        (
            "Look",
            {
                "fields": [
                    "primary_color",
                    "current_logo",
                    "logo_upload",
                    "remove_logo",
                    "logo_url",
                    "logo_alt_text",
                    "favicon_url",
                    "footer_text",
                ]
            },
        ),
        ("Help", {"fields": ["help_contact"]}),
        ("Schedule and LMS", {"fields": ["section_id_label", "section_id_help", "lms_name"]}),
        (
            "Features",
            {
                "fields": [
                    "require_review",
                    "show_instructor_emails",
                    "faculty_cvs",
                    "faculty_can_share",
                    "cv_pdf_max_mb",
                    "lms_setup_skipped",
                ]
            },
        ),
    ]

    class Media:
        js = ["syllabrary/admin-color.js"]

    @admin.display(description="Logo now")
    def current_logo(self, obj):
        src = obj.logo_src if obj else ""
        if not src:
            return "No logo. The Syllabrary mark is shown in the header."
        return format_html(
            '<img src="{}" alt="{}" style="max-height:48px;background:{};padding:6px;border-radius:6px">',
            src,
            obj.logo_alt_text,
            obj.primary_color,
        )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if form.cleaned_data.get("logo_upload"):
            audit.record("site.logo_uploaded", request, type=obj.logo_image_type, bytes=len(obj.logo_image or b""))
        elif form.cleaned_data.get("remove_logo"):
            audit.record("site.logo_removed", request)

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class TemplateSectionInline(admin.StackedInline):
    model = TemplateSection
    extra = 0
    prepopulated_fields = {"key": ("title",)}
    fields = [("title", "key"), ("kind", "order"), ("required", "locked", "public"), "help_text", "boilerplate"]


@admin.register(SyllabusTemplate)
class SyllabusTemplateAdmin(SharedTextNoticeMixin, admin.ModelAdmin):
    list_display = ["name", "is_default"]
    inlines = [TemplateSectionInline]


class SharedSectionInline(admin.TabularInline):
    model = SharedSection
    form = SharedSectionForm
    fields = ["name", "section_key", "mode", "active"]
    extra = 0
    show_change_link = True
    verbose_name_plural = "Shared sections (open one to edit its text)"

    def has_add_permission(self, request, obj=None):
        return False  # added from the Shared sections page, where the text editor is


class DepartmentInline(admin.TabularInline):
    model = Department
    fields = ["name", "subjects"]
    extra = 0
    show_change_link = True


class SyllabusAccessInline(admin.TabularInline):
    """People given access to this one syllabus (instructors of record need none)."""

    model = AccessGrant
    fk_name = "syllabus"
    fields = ["user", "level", "expires", "note", "granted_by"]
    readonly_fields = ["granted_by"]
    autocomplete_fields = ["user"]
    extra = 0
    verbose_name_plural = "Shared with (instructors of record can already edit)"


class DepartmentAccessInline(SyllabusAccessInline):
    fk_name = "department"
    verbose_name_plural = "Department editors (can start and edit every syllabus for these subjects)"


class CollegeAccessInline(SyllabusAccessInline):
    fk_name = "college"
    verbose_name_plural = "College editors (can start and edit every syllabus in its departments)"


class GrantedByMixin:
    """Inline grants added in the admin record who gave them."""

    def save_formset(self, request, form, formset, change):
        if formset.model is not AccessGrant:
            return super().save_formset(request, form, formset, change)
        for grant in formset.save(commit=False):
            if grant.pk is None:
                grant.granted_by = request.user
            grant.save()
        for grant in formset.deleted_objects:
            grant.delete()
        formset.save_m2m()


@admin.register(College)
class CollegeAdmin(SharedTextNoticeMixin, GrantedByMixin, admin.ModelAdmin):
    list_display = ["name"]
    search_fields = ["name"]
    inlines = [DepartmentInline, CollegeAccessInline, SharedSectionInline]


@admin.register(SharedSection)
class SharedSectionAdmin(SharedTextNoticeMixin, admin.ModelAdmin):
    form = SharedSectionForm
    list_display = ["name", "applies_to", "section_key", "mode", "active", "updated"]
    list_filter = ["mode", "active", "section_key", "college", "department"]
    search_fields = ["name", "text"]
    fieldsets = [
        (
            None,
            {
                "fields": ["name", ("college", "department"), "section_key", "mode", "text", "active"],
                "description": (
                    "Shared text goes into one section of every syllabus it applies to. Locked text is shown "
                    "first, broadest first: institution, then college, then department. Editable text is where "
                    "faculty start, and the most specific one wins. Courses belong to a department by subject "
                    "prefix (see Departments) and to that department's college."
                ),
            },
        ),
    ]

    class Media:
        css = {"all": ["syllabrary/richtext.css"]}
        js = ["syllabrary/richtext.js"]

    @admin.display(description="Applies to")
    def applies_to(self, obj):
        return obj.source


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "start_date", "end_date"]


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ["subject", "number", "title", "has_outcomes", "description_checked"]
    list_filter = ["subject"]

    @admin.display(boolean=True, description="Learning outcomes")
    def has_outcomes(self, obj):
        return bool(obj.learning_outcomes.strip())

    search_fields = ["subject", "number", "title"]


class HasLoginFilter(admin.SimpleListFilter):
    """Instructors with or without a Syllabrary login (the Start a new term page links here)."""

    title = "login"
    parameter_name = "has_login"

    def lookups(self, request, model_admin):
        return [("yes", "Has a login"), ("no", "No login yet")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(user__isnull=False)
        if self.value() == "no":
            return queryset.filter(user__isnull=True)
        return queryset


@admin.register(Instructor)
class InstructorAdmin(admin.ModelAdmin):
    list_display = ["name", "external_id", "email", "user", "directory_link"]
    list_filter = [HasLoginFilter, "directory_link"]
    search_fields = ["name", "external_id", "email", "directory_person__institution_id"]
    autocomplete_fields = ["user", "directory_person"]
    actions = ["create_logins"]

    @admin.action(description="Create logins for selected instructors")
    def create_logins(self, request, queryset):
        made = []
        for inst in queryset:
            created = create_login(inst)
            if created:
                made.append((inst.name, created))
                self.log_change(request, inst, "Created a login (admin action)")
        if not made:
            self.message_user(request, "Everyone selected already has a login.", messages.WARNING)
            return
        details = "; ".join(f"{name}: {u} / {pw}" for name, (u, pw) in made)
        self.message_user(
            request,
            f"Created {len(made)} login(s). Passwords are shown only now, so pass them on securely: {details}",
            messages.SUCCESS,
        )


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ["__str__", "term", "crn", "modality", "listed", "sis_changed"]
    list_filter = ["term", "listed", "course__subject"]
    search_fields = ["crn", "course__subject", "course__number", "course__title", "title", "crosslist_group"]
    filter_horizontal = ["instructors"]


class ChangesWaitingFilter(admin.SimpleListFilter):
    title = "changes waiting for review"
    parameter_name = "changes_waiting"

    def lookups(self, request, model_admin):
        return [("yes", "Yes")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(revision_submitted_at__isnull=False)
        return queryset


class SyllabusVersionInline(admin.TabularInline):
    """Published versions are an archive: listed here, never edited or deleted."""

    model = SyllabusVersion
    fields = ["number", "published_at", "published_by", "note", "view"]
    readonly_fields = fields
    extra = 0
    can_delete = False
    verbose_name_plural = "Published versions (public archive)"

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Public page")
    def view(self, obj):
        return format_html('<a href="{}">View version {}</a>', obj.get_absolute_url(), obj.number)


@admin.register(AccessGrant)
class AccessGrantAdmin(admin.ModelAdmin):
    """Give someone access to one syllabus, a department's syllabi, or a college's.

    Saving, changing and deleting grants are recorded in the audit trail.
    """

    list_display = ["user", "level", "scope", "expires", "is_active", "granted_by", "created"]
    list_filter = ["level", "department", "college"]
    search_fields = ["user__username", "user__email", "user__first_name", "user__last_name", "note"]
    autocomplete_fields = ["user", "syllabus"]
    fields = ["user", "syllabus", "department", "college", "level", "expires", "note", "granted_by", "created"]
    readonly_fields = ["granted_by", "created"]

    @admin.display(boolean=True, description="Active")
    def is_active(self, obj):
        return obj.active

    def save_model(self, request, obj, form, change):
        if not change:
            obj.granted_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(Syllabus)
class SyllabusAdmin(GrantedByMixin, admin.ModelAdmin):
    list_display = ["__str__", "owner", "status", "changes_waiting", "updated", "published_at"]
    list_filter = ["status", ChangesWaitingFilter, "term", "course__subject"]
    search_fields = ["course__subject", "course__number", "course__title", "owner__username"]
    readonly_fields = ["uuid", "created", "updated", "published_at", "copied_from", "revision_submitted_at"]
    inlines = [SyllabusAccessInline, SyllabusVersionInline]
    actions = ["publish_selected", "unpublish_selected", "give_to_instructor"]
    # Search boxes, not lists of every section and user (those would load thousands of rows).
    autocomplete_fields = ["owner", "sections"]

    KEEP_ARCHIVE = (
        "Published versions are the public archive and can't be deleted. To take a syllabus off the public "
        "site, use the 'Unpublish selected syllabi' action: it becomes a draft and its versions are kept."
    )

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.versions.exists():
            return False
        return super().has_delete_permission(request, obj)

    def delete_view(self, request, object_id, extra_context=None):
        obj = self.get_object(request, admin.utils.unquote(object_id))
        if obj is not None and obj.versions.exists():
            self.message_user(request, "This syllabus has been published. " + self.KEEP_ARCHIVE, messages.ERROR)
            return redirect(reverse("admin:syllabrary_syllabus_change", args=[obj.pk]))
        return super().delete_view(request, object_id, extra_context)

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            func, name, description = actions["delete_selected"]
            actions["delete_selected"] = (self._delete_unpublished_only, name, description)
        return actions

    @staticmethod
    def _delete_unpublished_only(modeladmin, request, queryset):
        kept = queryset.filter(versions__isnull=False).distinct().count()
        if kept:
            modeladmin.message_user(
                request,
                f"Nothing was deleted: {kept} of the selected syllabi have been published. " + modeladmin.KEEP_ARCHIVE,
                messages.ERROR,
            )
            return None
        return delete_selected(modeladmin, request, queryset)

    def save_model(self, request, obj, form, change):
        if change and "owner" in form.changed_data:
            old = Syllabus.objects.get(pk=obj.pk).owner
            super().save_model(request, obj, form, change)
            audit.record(
                "syllabus.owner_changed",
                request,
                obj=obj,
                old_owner=old.get_username(),
                new_owner=obj.owner.get_username(),
                reason="changed by an administrator in the admin",
            )
            return
        super().save_model(request, obj, form, change)

    @admin.action(description="Give selected syllabi to their current instructor of record")
    def give_to_instructor(self, request, queryset):
        moved = 0
        for s in queryset:
            if access.follow_instructor_of_record(s, request, "matched to the instructor of record (admin action)"):
                moved += 1
                self.log_change(request, s, "Given to the instructor of record (admin action)")
        self.message_user(
            request,
            f"Moved {moved} of {queryset.count()} selected syllabi. The rest are already owned by an instructor "
            "of record, or no instructor of record can sign in yet.",
        )

    @admin.display(description="Changes waiting", boolean=True)
    def changes_waiting(self, obj):
        return obj.revision_submitted_at is not None

    @admin.action(description="Publish selected syllabi (approves submitted changes as a new version)")
    def publish_selected(self, request, queryset):
        made = 0
        for s in queryset:
            version = s.publish(note=s.change_note, by=request.user)
            if version:
                made += 1
                self.log_change(request, s, f"Published version {version.number} (admin action)")
        self.message_user(
            request,
            f"Published {queryset.count()} syllabi; {made} new version{'s' if made != 1 else ''}. "
            "Earlier versions stay public in each syllabus's version history.",
        )

    @admin.action(description="Unpublish selected syllabi (back to draft; versions are kept)")
    def unpublish_selected(self, request, queryset):
        published = list(queryset.filter(status=Syllabus.Status.PUBLISHED))
        count = Syllabus.objects.filter(pk__in=[s.pk for s in published]).update(
            status=Syllabus.Status.DRAFT, revision_submitted_at=None, updated=timezone.now()
        )
        for s in published:
            self.log_change(request, s, "Unpublished (admin action); versions kept")
        self.message_user(
            request,
            f"Unpublished {count} syllabi. They're drafts again: the public page and version "
            "history are hidden, and nothing is deleted. Publishing again brings them back.",
        )


@admin.register(FacultyProfile)
class FacultyProfileAdmin(admin.ModelAdmin):
    """Faculty edit their own CVs at /my/cv/. Admins can review them and untick
    "public" to take one down."""

    list_display = ["instructor", "public", "has_pdf", "pdf_tagged", "updated"]
    list_filter = ["public", "pdf_tagged"]
    search_fields = ["instructor__name"]
    autocomplete_fields = ["instructor"]
    readonly_fields = ["pdf_name", "pdf_size", "pdf_uploaded", "pdf_tagged", "updated"]

    @admin.display(boolean=True, description="PDF")
    def has_pdf(self, obj):
        return obj.has_pdf()


@admin.register(Department)
class DepartmentAdmin(SharedTextNoticeMixin, GrantedByMixin, admin.ModelAdmin):
    list_display = ["name", "college", "subjects", "active"]
    list_filter = ["active", "college"]
    search_fields = ["name", "subjects", "sis_names"]
    filter_horizontal = ["chairs"]
    fields = ["name", "college", "subjects", "sis_names", "active", "chairs"]
    inlines = [DepartmentAccessInline, SharedSectionInline]

    def changelist_view(self, request, extra_context=None):
        messages.info(
            request,
            format_html(
                "Moving subjects or single courses, merging and retiring departments is easier on the "
                '<a href="{}">Departments page</a>. Choose chairs and department editors here.',
                reverse("syllabrary:departments"),
            ),
        )
        return super().changelist_view(request, extra_context)


@admin.register(CourseDepartment)
class CourseDepartmentAdmin(SharedTextNoticeMixin, admin.ModelAdmin):
    list_display = ["subject", "number", "department", "set_by", "updated"]
    list_filter = ["department"]
    search_fields = ["subject", "number", "department__name"]
    readonly_fields = ["set_by", "updated"]


@admin.register(DepartmentRefresh)
class DepartmentRefreshAdmin(admin.ModelAdmin):
    list_display = ["started", "status", "source", "trigger", "rows", "subjects_added", "courses_added", "differs"]
    list_filter = ["status"]
    readonly_fields = [f.name for f in DepartmentRefresh._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# Single sign-on is configured in .env (config/sso.py), not in the admin, and
# Syllabrary keeps no tokens or extra email addresses: hide those allauth pages.
# "Social accounts" stays while single sign-on is on, so administrators can see
# whose institutional identity is linked to which account.
def _hide_allauth_admin():
    # Import allauth's admin modules now (they would load after this one) so
    # their registrations exist to remove; Python won't run them twice.
    import allauth.account.admin  # noqa: F401
    import allauth.socialaccount.admin  # noqa: F401
    from allauth.account.models import EmailAddress
    from allauth.socialaccount.models import SocialAccount, SocialApp, SocialToken
    from django.conf import settings

    hidden = [EmailAddress, SocialApp, SocialToken]
    if not settings.SSO_ENABLED:
        hidden.append(SocialAccount)  # nothing to show until single sign-on is on
    for model in hidden:
        if admin.site.is_registered(model):
            admin.site.unregister(model)


_hide_allauth_admin()
admin_site.install()


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """The audit trail, read-only. Nobody can add, change or delete events here."""

    list_display = ["time", "event", "username", "object_repr", "ip"]
    list_filter = ["event", ("time", admin.DateFieldListFilter)]
    search_fields = ["username", "object_repr", "event", "ip", "object_id"]
    date_hierarchy = "time"
    readonly_fields = [f.name for f in AuditEvent._meta.fields]
    actions = ["export_csv"]
    list_per_page = 100

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        # Keep only the export (Django adds "delete selected" otherwise).
        actions = super().get_actions(request)
        return {k: v for k, v in actions.items() if k == "export_csv"}

    @admin.action(description="Export selected events to CSV", permissions=["view"])
    def export_csv(self, request, queryset):
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="syllabrary-audit-events.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["time", "event", "user", "ip", "object type", "object id", "object", "details", "hash"])
        count = 0
        for e in queryset.order_by("time", "id").iterator():
            details = "; ".join(f"{k}={v}" for k, v in sorted(e.details.items()))
            cells = [e.time.isoformat(), e.event, e.username, e.ip, e.object_type, e.object_id, e.object_repr]
            # Cells starting with = + - @ could run as formulas in a spreadsheet.
            cells = [("'" + c) if c[:1] in ("=", "+", "-", "@") else c for c in [*cells, details]]
            writer.writerow([*cells, e.hash])
            count += 1
        audit.record("export.audit_csv", request, events=count)
        return response


@admin.register(HealthAlert)
class HealthAlertAdmin(admin.ModelAdmin):
    """Problems check_health found and emailed about. Read-only; the Site check page shows the live state."""

    list_display = ["title", "active", "first_seen", "last_seen", "last_sent", "resolved"]
    list_filter = ["active"]
    readonly_fields = [f.name for f in HealthAlert._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TwoFactorDevice)
class TwoFactorDeviceAdmin(admin.ModelAdmin):
    """Who has set up two-factor sign-in. Delete a row to reset someone who lost their phone:
    they set up their app again at their next sign-in (or: manage.py reset_two_factor USERNAME)."""

    list_display = ["user", "confirmed", "last_used", "recovery_codes_left"]
    search_fields = ["user__username", "user__email"]
    fields = ["user", "confirmed", "last_used", "recovery_codes_left"]
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def delete_model(self, request, obj):
        audit.record("auth.two_factor_reset", request, id=obj.user_id, object=str(obj.user))
        super().delete_model(request, obj)


@admin.register(DirectoryPerson)
class DirectoryPersonAdmin(admin.ModelAdmin):
    """The instructor directory as last read. Read-only: the IT department's table is the place to change it."""

    list_display = ["institution_id", "display_name", "email", "sso_id", "active", "last_seen"]
    list_filter = ["active"]
    search_fields = ["institution_id", "email", "sso_id", "name", "first_name", "last_name"]
    readonly_fields = [f.name for f in DirectoryPerson._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DirectoryRefresh)
class DirectoryRefreshAdmin(admin.ModelAdmin):
    list_display = ["started", "status", "source", "trigger", "rows", "linked", "emails_updated", "unmatched"]
    list_filter = ["status"]
    readonly_fields = [f.name for f in DirectoryRefresh._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
