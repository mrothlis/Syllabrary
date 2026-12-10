import json

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .lms.keys import RETIRE_AFTER_DAYS, create_key, retire_keys
from .models import LTIContextLink, LTIKey, LTIPlatform, LTIUser


@admin.register(LTIPlatform)
class LTIPlatformAdmin(admin.ModelAdmin):
    list_display = ["name", "issuer", "client_id", "active", "last_launch_at"]
    readonly_fields = ["tool_values", "last_launch_identifiers", "last_launch_at"]
    fieldsets = [
        (None, {"fields": ["name", "active", "tool_values"]}),
        ("Connecting LMS accounts to Syllabrary logins", {"fields": ["trust_email_for_linking"]}),
        ("Values from the LMS", {"fields": ["issuer", "client_id", "deployment_ids", "auth_login_url", "key_set_url"]}),
        (
            "Finding the sections for an LMS course",
            {
                "description": "Optional. Without a rule, each instructor picks their sections the first time "
                "they open the link in a course, and Deep Linking links carry their sections with them.",
                "fields": [
                    "mapping_source",
                    "mapping_pattern",
                    "mapping_term_source",
                    "mapping_term",
                    "last_launch_identifiers",
                    "last_launch_at",
                ],
            },
        ),
        ("Framing", {"fields": ["frame_origins"], "classes": ["collapse"]}),
    ]

    @admin.display(description="Values to give the LMS")
    def tool_values(self, obj):
        return format_html('Listed on the <a href="{}">LMS setup page</a>.', reverse("lti:setup"))

    @admin.display(description="Course identifiers from the last launch")
    def last_launch_identifiers(self, obj):
        if not obj or not obj.last_launch:
            return "No launches yet. Open the tool once from a course in the LMS."
        return format_html("<pre>{}</pre>", json.dumps(obj.last_launch, indent=2))


@admin.register(LTIContextLink)
class LTIContextLinkAdmin(admin.ModelAdmin):
    list_display = ["__str__", "platform", "context_id", "linked_by", "updated"]
    search_fields = ["context_id", "context_title"]
    filter_horizontal = ["sections"]


@admin.register(LTIUser)
class LTIUserAdmin(admin.ModelAdmin):
    list_display = ["user", "platform", "sub"]
    search_fields = ["user__username", "user__email", "sub"]
    raw_id_fields = ["user"]


@admin.register(LTIKey)
class LTIKeyAdmin(admin.ModelAdmin):
    list_display = ["kid", "active", "created"]
    fields = ["kid", "active", "created"]
    readonly_fields = ["kid", "created"]
    actions = ["rotate", "retire"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Create a new signing key (keeps old keys published)")
    def rotate(self, request, queryset):
        key = create_key()
        self.log_addition(request, key, f"Created signing key {key.kid} (admin action)")
        self.message_user(request, f"New signing key {key.kid} is now active.")

    @admin.action(description=f"Stop publishing keys replaced more than {RETIRE_AFTER_DAYS} days ago")
    def retire(self, request, queryset):
        gone = retire_keys(RETIRE_AFTER_DAYS)
        for kid in gone:
            self.message_user(request, f"Retired signing key {kid}: it is no longer published.")
        if not gone:
            self.message_user(request, f"No keys were replaced more than {RETIRE_AFTER_DAYS} days ago.")
