"""The JSON configuration Canvas reads to register Syllabrary as an LTI 1.3 tool.

A Canvas administrator creates an LTI developer key and either pastes this
JSON or gives Canvas its address (/lti/canvas.json). It holds only public
values: the tool's own URLs and public key set address.
"""

from __future__ import annotations

from django.http import JsonResponse
from django.urls import reverse

from syllabrary.models import SiteSettings

# Canvas fills these in at every launch. Course mapping can use them as
# custom:course_sis_id, custom:section_sis_ids and custom:term.
CUSTOM_FIELDS = {
    "course_sis_id": "$Canvas.course.sisSourceId",
    "section_sis_ids": "$Canvas.course.sectionSisSourceIds",
    "term": "$Canvas.term.name",
}


def config(request):
    def url(name):
        return request.build_absolute_uri(reverse(name))

    launch = url("lti:launch")
    title = SiteSettings.load().site_title or "Syllabrary"
    data = {
        "title": title,
        "description": "Shows the course's syllabus from the syllabus library, and lets instructors add a "
        "link to it in their course.",
        "oidc_initiation_url": url("lti:login"),
        "target_link_uri": launch,
        "public_jwk_url": url("lti:jwks"),
        "scopes": [],
        "extensions": [
            {
                "domain": request.get_host(),
                "tool_id": "syllabrary",
                "platform": "canvas.instructure.com",
                # "public" sends the instructor's name and email, which Syllabrary
                # needs to match an instructor to their login.
                "privacy_level": "public",
                "settings": {
                    "text": "Syllabus",
                    "placements": [
                        {
                            "placement": "link_selection",
                            "message_type": "LtiDeepLinkingRequest",
                            "target_link_uri": launch,
                            "text": "Syllabus",
                        },
                        {
                            "placement": "course_navigation",
                            "message_type": "LtiResourceLinkRequest",
                            "target_link_uri": launch,
                            "text": "Syllabus",
                            "default": "disabled",
                        },
                    ],
                },
            }
        ],
        "custom_fields": dict(CUSTOM_FIELDS),
    }
    response = JsonResponse(data, json_dumps_params={"indent": 2})
    response["Access-Control-Allow-Origin"] = "*"
    return response
