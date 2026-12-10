"""Administrator pages: Site check (is everything set up and healthy?) and Start a new term."""

import csv

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import audit, mail, new_term, sitecheck
from .models import HealthAlert, SiteSettings, Term, TermChecklistItem


@staff_member_required
def site_check(request):
    """Green, yellow or red for each setting and job, with a link to how to fix it."""
    report = sitecheck.summary(sitecheck.run_all(request))
    return render(
        request,
        "syllabrary/site_check.html",
        {
            **report,
            "alerts": HealthAlert.objects.filter(active=True),
            "can_test_email": mail.configured() and request.user.email,
        },
    )


@staff_member_required
@require_POST
def send_test_email(request):
    """Email the signed-in administrator, to prove the relay settings work."""
    email_test_to(request)
    return redirect(reverse("syllabrary:site_check") + "#check-email")


def email_test_to(request) -> bool:
    """Send the test email to the signed-in person and say how it went. Also used on the Connections page."""
    to = request.user.email
    if not to:
        messages.error(request, "Your account has no email address. Add one in the admin under Users, then try again.")
    elif not mail.configured():
        messages.error(request, "Email isn't set up yet. Set EMAIL_HOST first (see the help link).")
    elif mail.send([to], "Test email", mail.test_body()):
        audit.record("email.test_sent", request, to=to)
        messages.success(request, f"Sent a test email to {to}. If it doesn't arrive, check spam, then ask IT.")
        return True
    else:
        messages.error(
            request,
            "The mail relay didn't take the email. The server log says why; check EMAIL_HOST, EMAIL_PORT and "
            "that IT allows this server to send.",
        )
    return False


def _term_or_404(code):
    return get_object_or_404(Term, code=code)


@staff_member_required
def new_term_page(request):
    """The Start a new term checklist for one term, with each step's live status."""
    terms = list(Term.objects.all())
    term = new_term.choose_term(request.GET.get("term"))
    if term is None:
        return render(request, "syllabrary/new_term.html", {"terms": terms, "term": None})
    items = new_term.steps(term)
    done = sum(1 for s in items if s.done)
    site = SiteSettings.load()
    return render(
        request,
        "syllabrary/new_term.html",
        {
            "terms": terms,
            "term": term,
            "steps": items,
            "done": done,
            "total": len(items),
            "reminder": new_term.reminder_text(term, mail.site_url(request), site.help_contact),
        },
    )


@staff_member_required
@require_POST
def new_term_mark(request, code):
    """Mark a by-hand step done, or not done after all."""
    term = _term_or_404(code)
    key = request.POST.get("step", "")
    if key not in new_term.MANUAL:
        raise Http404
    if request.POST.get("action") == "undo":
        TermChecklistItem.objects.filter(term=term, key=key).delete()
        audit.record("term.step_unmarked", request, obj=term, step=key)
    else:
        TermChecklistItem.objects.update_or_create(
            term=term, key=key, defaults={"done_by": request.user.get_username()[:150]}
        )
        audit.record("term.step_marked", request, obj=term, step=key)
    return redirect(reverse("syllabrary:new_term") + f"?term={term.code}#step-{key}")


@staff_member_required
def new_term_instructors(request, code):
    """The term's instructors and email addresses, for the note to faculty."""
    term = _term_or_404(code)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="instructors-{term.code}.csv"'
    response.write("﻿")
    writer = csv.writer(response)
    writer.writerow(["name", "email", "has login"])
    count = 0
    for i in new_term.term_instructors(term):
        cells = [i.name, i.email or ""]
        cells = [("'" + c) if c[:1] in ("=", "+", "-", "@") else c for c in cells]
        writer.writerow([*cells, "yes" if i.user_id else "no"])
        count += 1
    audit.record("export.term_instructors", request, obj=term, rows=count)
    return response
