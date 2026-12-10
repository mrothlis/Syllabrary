"""Public instructor pages and the optional faculty CV editor."""

import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import http_date

from . import audit
from .forms import FacultyCVForm
from .models import FacultyProfile, Instructor, SiteSettings, Syllabus, term_order
from .pdfcheck import looks_tagged
from .security_headers import PDF_POLICY
from .views import safe_next


def instructor(request, pk):
    """An instructor's published syllabi and, if they chose to post one, their CV.

    Only shows what is already public (name and published syllabi) plus what
    the instructor opted into. Instructors with neither get a 404, so the page
    is not a directory of everyone in the SIS.
    """
    person = get_object_or_404(Instructor.objects.select_related("profile"), pk=pk)
    syllabi = list(
        Syllabus.objects.filter(status=Syllabus.Status.PUBLISHED, sections__instructors=person)
        .select_related("course", "term")
        .distinct()
        .order_by(*term_order("term"), "course__subject", "course__number")
    )
    cv = person.public_profile()
    if not syllabi and not cv:
        raise Http404
    return render(request, "syllabrary/instructor.html", {"person": person, "syllabi": syllabi, "cv": cv})


def instructor_list(request):
    """Every instructor who has chosen to post a CV, so students can find them without a syllabus."""
    if not SiteSettings.load().faculty_cvs:
        raise Http404
    people = [
        p
        for p in FacultyProfile.objects.filter(public=True).select_related("instructor").order_by("instructor__name")
        if p.has_content()
    ]
    return render(request, "syllabrary/instructor_list.html", {"profiles": people})


def instructor_cv_pdf(request, pk):
    person = get_object_or_404(Instructor.objects.select_related("profile"), pk=pk)
    cv = person.public_profile()
    if not cv or not cv.has_pdf():
        raise Http404
    filename = re.sub(r"[^A-Za-z0-9]+", "-", person.name).strip("-") or "instructor"
    resp = HttpResponse(bytes(cv.pdf), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{filename}-CV.pdf"'
    # The file came from a faculty member's upload: the browser must treat it
    # only as a PDF, and anything active in it runs with no access to this site.
    resp["Content-Security-Policy"] = PDF_POLICY
    resp["X-Content-Type-Options"] = "nosniff"
    if cv.pdf_uploaded:
        resp["Last-Modified"] = http_date(cv.pdf_uploaded.timestamp())
    return resp


@login_required
def my_cv(request):
    site = SiteSettings.load()
    if not site.faculty_cvs:
        raise Http404
    person = Instructor.objects.filter(user=request.user).first()
    if person is None:
        return render(request, "syllabrary/my_cv.html", {"person": None})
    profile = FacultyProfile.objects.filter(instructor=person).first() or FacultyProfile(instructor=person)

    if request.method == "POST" and request.POST.get("action") == "delete":
        if not request.POST.get("confirm_delete"):
            messages.error(request, "Tick the box to confirm you want to delete your CV.")
        elif profile.pk:
            audit.record("cv.deleted", request, obj=person)
            profile.delete()
            messages.success(request, "Your CV has been deleted.")
        return redirect("syllabrary:my_cv")

    form = FacultyCVForm(request.POST or None, request.FILES or None, instance=profile, max_mb=site.cv_pdf_max_mb)
    if request.method == "POST" and form.is_valid():
        profile = form.save(commit=False)
        upload = form.cleaned_data.get("pdf_upload")
        if upload:
            profile.pdf = upload.data
            profile.pdf_name = upload.name[:255]
            profile.pdf_size = len(upload.data)
            profile.pdf_uploaded = timezone.now()
            profile.pdf_tagged = looks_tagged(upload.data)
        elif form.cleaned_data.get("remove_pdf"):
            profile.clear_pdf()
        profile.save()
        audit.record(
            "cv.saved",
            request,
            obj=person,
            public=profile.public,
            pdf="uploaded" if upload else ("removed" if form.cleaned_data.get("remove_pdf") else "unchanged"),
        )
        if not profile.public:
            messages.success(request, "CV saved. It is private until you tick “Show my CV publicly”.")
        elif profile.has_content():
            messages.success(
                request,
                "CV saved. It is public on your instructor page, which students reach by "
                "selecting your name on any of your syllabi.",
            )
        else:
            messages.warning(
                request,
                "Saved, but there is nothing to show yet. Fill in at least one part of the "
                "form or upload a PDF, and your CV will appear on your instructor page.",
            )
        if upload and not profile.pdf_tagged:
            messages.warning(
                request,
                "Your PDF does not appear to have accessibility tags, so screen readers may not read it well. "
                "See the guidance below on saving a tagged PDF, or fill in the form so your CV is also on the page.",
            )
        return redirect(safe_next(request) or "syllabrary:my_cv")

    return render(
        request,
        "syllabrary/my_cv.html",
        {
            "person": person,
            "profile": profile,
            "form": form,
            "has_syllabi": Syllabus.objects.filter(
                status=Syllabus.Status.PUBLISHED, sections__instructors=person
            ).exists(),
        },
    )
