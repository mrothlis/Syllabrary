"""Stored settings and short-lived records for LMS (LTI 1.3) integration.

An LMS administrator registers Syllabrary once; the matching registration
here (an :class:`LTIPlatform`) tells Syllabrary how to trust that LMS and how
to find the SIS sections behind each LMS course. Nothing here is specific to
one LMS or one institution.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

DEFAULT_SECTION_PATTERN = r"(?P<term>\d{6})[._\-: ](?P<crn>\d{4,6})"

MAPPING_SOURCE_HELP = (
    "Which launch value holds the section ID (and, often, the term code): context_label, context_title, "
    "context_id, course_section_sourcedid, course_offering_sourcedid, or custom:NAME for a custom parameter "
    "set on the tool in the LMS. Leave blank to have instructors pick their sections once per course."
)
TERM_SOURCE_HELP = (
    "Optional. Use when the value above has no term in it: the launch value that holds the term, named "
    "the same way (for example custom:term). It can hold the term code or the term name exactly as in "
    "Syllabrary (for example Spring 2027)."
)
FIXED_TERM_HELP = (
    "Optional, last resort: a term code to use when neither the pattern nor the term value gives one. "
    "Remember to change it each term."
)


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def validate_pattern(value: str) -> None:
    try:
        compiled = re.compile(value)
    except re.error as exc:
        raise ValidationError(f"Not a valid regular expression: {exc}") from exc
    if "crn" not in compiled.groupindex:
        raise ValidationError(
            "The pattern needs a named group (?P<crn>...) for the section ID, and usually (?P<term>...) for the term."
        )


class LTIPlatform(models.Model):
    """One LMS registration (D2L Brightspace, Canvas, Moodle, Blackboard...)."""

    name = models.CharField(max_length=200, help_text="For your reference, e.g. Brightspace production.")
    active = models.BooleanField(default=True)
    issuer = models.CharField(
        max_length=255, help_text="The platform's issuer (iss), usually its base URL, e.g. https://lms.example.edu."
    )
    client_id = models.CharField(max_length=255, help_text="The client ID the LMS assigned to Syllabrary.")
    deployment_ids = models.TextField(
        blank=True,
        help_text="Deployment IDs allowed to launch, one per line. Leave blank to accept any deployment "
        "of this client ID.",
    )
    auth_login_url = models.URLField(
        max_length=500, help_text="The platform's OpenID Connect authentication endpoint (OIDC auth URL)."
    )
    key_set_url = models.URLField(max_length=500, help_text="The platform's public key set (JWKS) URL.")
    frame_origins = models.TextField(
        blank=True,
        help_text="Extra web origins allowed to show Syllabrary in a frame, one per line "
        "(e.g. https://lms.example.edu). The issuer's origin is always allowed.",
    )
    mapping_source = models.CharField(max_length=100, blank=True, help_text=MAPPING_SOURCE_HELP)
    mapping_pattern = models.CharField(
        max_length=300,
        default=DEFAULT_SECTION_PATTERN,
        validators=[validate_pattern],
        help_text="Regular expression with a named group crn (the section ID) and, unless the term comes from "
        "the settings below, a named group term, matched against the value above. "
        "Every match counts, so one LMS course can cover several sections.",
    )
    trust_email_for_linking = models.BooleanField(
        default=False,
        help_text="Off (recommended): the first time an instructor opens Syllabrary from this LMS, they sign in "
        "to Syllabrary once to connect the two accounts. On: Syllabrary connects them by the email address "
        "the LMS sends, for the Instructor role only. Turn on only if this LMS's email addresses can't be "
        "changed by their owners and are never reused. See docs/lms-lti.md.",
    )
    mapping_term_source = models.CharField("term value", max_length=100, blank=True, help_text=TERM_SOURCE_HELP)
    mapping_term = models.CharField("fixed term code", max_length=20, blank=True, help_text=FIXED_TERM_HELP)
    last_launch = models.JSONField(
        default=dict,
        blank=True,
        editable=False,
        help_text="Course identifiers from the most recent launch (no personal details), to help set up mapping.",
    )
    last_launch_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "LTI platform"
        constraints = [models.UniqueConstraint(fields=["issuer", "client_id"], name="unique_lti_client")]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        try:
            groups = set(re.compile(self.mapping_pattern or "").groupindex)
        except re.error:
            return  # the field validator reports it
        if "term" not in groups and not (self.mapping_term_source.strip() or self.mapping_term.strip()):
            raise ValidationError(
                {
                    "mapping_pattern": "This pattern has no (?P<term>...) group, so fill in a term value or a "
                    "fixed term code below."
                }
            )

    def mapping_rule(self):
        """The rule that finds SIS sections for a launch from this LMS."""
        from integrations.lms.base import PatternMappingRule

        return PatternMappingRule(
            self.mapping_source,
            self.mapping_pattern,
            term_source=self.mapping_term_source,
            fixed_term=self.mapping_term,
            term_lookup=term_code_for,
        )

    def allowed_deployments(self) -> list[str]:
        return [d.strip() for d in self.deployment_ids.splitlines() if d.strip()]

    def accepts_deployment(self, deployment_id: str) -> bool:
        allowed = self.allowed_deployments()
        return not allowed or deployment_id in allowed

    def frame_ancestors(self) -> list[str]:
        origins = [_origin(self.issuer)] + [_origin(o.strip()) for o in self.frame_origins.splitlines()]
        return list(dict.fromkeys(o for o in origins if o))


def term_code_for(value: str) -> str:
    """A term code from a launch value holding either a term code or a term name."""
    from syllabrary.models import Term

    value = value.strip()
    if not value:
        return ""
    term = Term.objects.filter(code=value).first() or Term.objects.filter(name__iexact=value).first()
    return term.code if term else value


class LTIKey(models.Model):
    """The tool's own RSA signing key. Its public half is published at /lti/jwks.json."""

    kid = models.CharField(max_length=64, unique=True)
    private_key = models.TextField(help_text="PEM. Never share this.")
    active = models.BooleanField(
        default=True, help_text="Signs new messages. Inactive keys stay published until retired."
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "LTI tool key"
        ordering = ["-created"]

    def __str__(self) -> str:
        return self.kid


class LTIState(models.Model):
    """The state and nonce Syllabrary issued at OIDC login, used once at launch."""

    state = models.CharField(max_length=64, unique=True)
    nonce = models.CharField(max_length=64)
    platform = models.ForeignKey(LTIPlatform, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)


class LTIContextLink(models.Model):
    """Sections an instructor chose for an LMS course that no automatic rule matched."""

    platform = models.ForeignKey(LTIPlatform, on_delete=models.CASCADE)
    context_id = models.CharField(max_length=255)
    context_title = models.CharField(max_length=255, blank=True)
    sections = models.ManyToManyField("syllabrary.Section", related_name="lti_links")
    linked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "LTI course link"
        constraints = [models.UniqueConstraint(fields=["platform", "context_id"], name="unique_lti_context")]

    def __str__(self) -> str:
        return self.context_title or self.context_id


class LTIUser(models.Model):
    """An LMS user (platform + sub) matched to a Syllabrary login."""

    platform = models.ForeignKey(LTIPlatform, on_delete=models.CASCADE)
    sub = models.CharField(max_length=255)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lti_accounts")

    class Meta:
        verbose_name = "LTI user"
        constraints = [models.UniqueConstraint(fields=["platform", "sub"], name="unique_lti_user")]


class LTIUsedToken(models.Model):
    """A signed page token (course linking, Deep Linking) that was already used, so it works only once."""

    jti = models.CharField(max_length=64, unique=True)
    created = models.DateTimeField(auto_now_add=True)


class LTIHandoff(models.Model):
    """A single-use, short-lived sign-in link from an LMS launch to the editor in a new tab."""

    token = models.CharField(max_length=64, unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    next_url = models.CharField(max_length=300)
    created = models.DateTimeField(auto_now_add=True)
