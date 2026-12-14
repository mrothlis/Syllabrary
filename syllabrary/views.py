import csv
import io
import re

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.utils.http import http_date, url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from integrations.directory.registry import configured as directory_configured
from integrations.sis import columns

from . import access, audit, bulk_copy, departments, directory, richtext, setup_checklist, sync_runs
from . import help as faculty_help
from .forms import CopyForwardForm, ScheduleImportForm, SectionAnswerForm, StartSyllabusForm
from .importer import ImportError_, import_uploaded
from .models import (
    DirectoryPerson,
    DirectoryRefresh,
    Instructor,
    ScheduleSyncRun,
    Section,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
    SyllabusVersion,
    Term,
    term_order,
)
from .versions import compare

# --- Public library -------------------------------------------------------------


def search_terms(q: str) -> list[str]:
    """Split a search into words, and "ENGL1101" into "ENGL" and "1101"."""
    words = []
    for word in q.split():
        words.extend(part for part in re.split(r"(?<=[A-Za-z])(?=\d)", word) if part)
    return words[:8]


def search_filter(q: str) -> Q:
    """Every word must match the subject, course number, title, a CRN or an instructor."""
    condition = Q()
    for word in search_terms(q):
        condition &= (
            Q(course__subject__iexact=word)
            | Q(course__number__istartswith=word)
            | Q(course__title__icontains=word)
            | Q(sections__course__subject__iexact=word)  # cross-listed courses
            | Q(sections__course__number__istartswith=word)
            | Q(sections__title__icontains=word)  # topics
            | Q(sections__crn=word)
            | Q(sections__instructors__name__icontains=word)
        )
    return condition


def browse(request):
    qs = (
        Syllabus.objects.filter(status=Syllabus.Status.PUBLISHED)
        .select_related("course", "term")
        .prefetch_related("sections__instructors")
    )
    terms = list(Term.objects.filter(syllabi__status=Syllabus.Status.PUBLISHED).distinct())
    subject = request.GET.get("subject", "").strip().upper()
    q = request.GET.get("q", "").strip()
    # The front page shows the current (or next) term; "all" shows every term,
    # and so does a search from elsewhere (such as the not-found page) that names no term.
    term = request.GET.get("term")
    if term is None:
        default = default_term(terms) if not (q or subject) else None
        term = default.code if default else "all"
    if term and term != "all":
        qs = qs.filter(term__code=term)
    if subject:
        qs = qs.filter(Q(course__subject=subject) | Q(sections__course__subject=subject)).distinct()
    if q:
        qs = qs.filter(search_filter(q)).distinct()
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    subjects = (
        Syllabus.objects.filter(status=Syllabus.Status.PUBLISHED)
        .values_list("course__subject", flat=True)
        .distinct()
        .order_by("course__subject")
    )
    return render(
        request,
        "syllabrary/browse.html",
        {
            "page": page,
            "terms": terms,
            "subjects": subjects,
            "filters": {"term": term, "subject": subject, "q": q},
            "searching": bool(q or subject or (term and term != "all")),
            "nothing_published": not terms,
        },
    )


def default_term(terms: list[Term]) -> Term | None:
    """The term running today, else the next to start, else the most recent one.

    Terms without dates fall back to their codes (higher codes are later).
    """
    if not terms:
        return None
    today = timezone.localdate()
    dated = [t for t in terms if t.start_date and t.end_date]
    current = [t for t in dated if t.start_date <= today <= t.end_date]
    if current:
        return min(current, key=lambda t: t.start_date)
    upcoming = [t for t in dated if t.start_date > today]
    if upcoming:
        return min(upcoming, key=lambda t: t.start_date)
    if dated:
        return max(dated, key=lambda t: t.end_date)
    return max(terms, key=lambda t: t.code)


def site_logo(request):
    """The logo uploaded in Site settings (PNG, JPEG or WebP, checked at upload)."""
    site = SiteSettings.load()
    if not site.has_logo_image or not site.logo_image:
        raise Http404
    resp = HttpResponse(bytes(site.logo_image), content_type=site.logo_image_type)
    resp["Content-Disposition"] = "inline"
    resp["Cache-Control"] = "public, max-age=86400"
    if site.logo_image_updated:
        resp["Last-Modified"] = http_date(site.logo_image_updated.timestamp())
    return resp


def detail(request, uuid):
    syllabus = get_object_or_404(Syllabus.objects.select_related("course", "term", "template"), uuid=uuid)
    is_editor = access.can_edit(request.user, syllabus)
    if syllabus.status != Syllabus.Status.PUBLISHED and not is_editor:
        raise Http404
    context = syllabus_context(syllabus, is_editor)
    context["has_changes"] = is_editor and syllabus.has_unpublished_changes()
    return render(request, "syllabrary/detail.html", context)


def syllabus_context(syllabus, is_editor: bool = False) -> dict:
    """Everything detail.html needs; also used by the LMS launch page.

    A published syllabus shows its current published version, so changes the
    instructor is still working on (or that wait for review) stay private.
    An unpublished one shows the working copy, to its editors only.
    """
    version = syllabus.current_version() if syllabus.status == Syllabus.Status.PUBLISHED else None
    if version:
        blocks = version.rendered_blocks(include_private=is_editor)
    else:
        blocks = []
        for s in syllabus.template.sections.all():
            if s.public or is_editor:
                parts = syllabus.parts(s)
                if parts:
                    blocks.append((s, parts))
    sections = list(syllabus.sections.select_related("term", "course").prefetch_related("instructors"))
    topics = {s.own_title for s in sections if s.own_title}
    return {
        "courses": syllabus.courses(),
        # A topics course: the section title, when every section shares it.
        "topic": topics.pop() if len(topics) == 1 and all(s.own_title for s in sections) else "",
        "syllabus": syllabus,
        "version": version,
        "version_count": syllabus.versions.count() if version else 0,
        "blocks": blocks,
        "sections": sections,
        "first": sections[0] if sections else None,
        "is_editor": is_editor,
    }


def _published_syllabus(uuid) -> Syllabus:
    return get_object_or_404(
        Syllabus.objects.select_related("course", "term", "template"),
        uuid=uuid,
        status=Syllabus.Status.PUBLISHED,
    )


def version_history(request, uuid):
    """Every published version, newest first, with what changed in each."""
    syllabus = _published_syllabus(uuid)
    syllabus.current_version()  # create version 1 for syllabi published before versions existed
    versions = list(syllabus.versions.all())
    entries = []
    for i, v in enumerate(versions):
        previous = versions[i + 1] if i + 1 < len(versions) else None
        entries.append(
            {
                "version": v,
                "previous": previous,
                "changes": compare(previous.blocks, v.blocks) if previous else None,
            }
        )
    return render(request, "syllabrary/versions.html", {"syllabus": syllabus, "entries": entries})


def version_detail(request, uuid, number):
    """One archived version, exactly as it was published."""
    syllabus = _published_syllabus(uuid)
    current = syllabus.current_version()
    version = get_object_or_404(SyllabusVersion, syllabus=syllabus, number=number)
    context = syllabus_context(syllabus)
    context.update(
        {
            "version": version,
            "blocks": version.rendered_blocks(),
            "archived": version.number != current.number,
            "current": current,
        }
    )
    return render(request, "syllabrary/detail.html", context)


def section_link(request, term_code, crn):
    """Stable link for one section, meant to be pasted into the LMS.

    It always shows the section's current published syllabus, so the link in
    the course never needs updating when the syllabus is revised.
    """
    section = get_object_or_404(Section.objects.select_related("course", "term"), term__code=term_code, crn=crn)
    syllabus = section.syllabi.filter(status=Syllabus.Status.PUBLISHED).first()
    if syllabus:
        return redirect(syllabus)
    instructors = []
    for person in section.instructors.all():
        # Emails show only if the site shows them, or the instructor chose to on their CV page.
        person.has_page = person.public_profile() is not None
        instructors.append(person)
    return render(request, "syllabrary/not_posted.html", {"section": section, "instructors": instructors})


# --- Faculty editor -------------------------------------------------------------


def safe_next(request) -> str:
    """The page to go to after "Save and continue" in the unsaved-changes dialog, if it is on this site."""
    url = request.POST.get("next", "")
    if url and url_has_allowed_host_and_scheme(
        url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return url
    return ""


def _editable(request, uuid, need=access.can_edit) -> Syllabus:
    """The syllabus, if the user may edit it (or do what ``need`` checks); else 404."""
    syllabus = get_object_or_404(Syllabus.objects.select_related("course", "term", "template", "owner"), uuid=uuid)
    if not access.can_edit(request.user, syllabus):
        raise Http404
    if need is not access.can_edit and not need(request.user, syllabus):
        raise PermissionDenied
    return syllabus


def _progress(syllabus, steps) -> dict:
    """How much the instructor has filled in. Sections the institution
    provides (locked) aren't the instructor's to fill, so they don't count."""
    own = [s for s in steps if not s.locked]
    done = {s.key for s in own if syllabus.is_filled(s)}
    return {
        "done_keys": done,
        "done_count": len(done),
        "own_count": len(own),
        "percent": round(100 * len(done) / len(own)) if own else 100,
    }


def _first_editable(steps, start: int = 1, direction: int = 1) -> int | None:
    """The number of the first step from start (1-based) that isn't locked, going forward or back."""
    n = start
    while 1 <= n <= len(steps):
        if not steps[n - 1].locked:
            return n
        n += direction
    return None


def _uncovered(sections):
    """Sections still listed in the SIS, in terms that have not ended, with no syllabus yet."""
    return (
        sections.filter(syllabi__isnull=True, listed=True)
        .filter(Term.not_ended_q("term__"))
        .select_related("course", "term")
        .prefetch_related("instructors")
        .order_by(*term_order("term"), "course__subject", "course__number", "section_number")
    )


def _my_sections(user):
    """Sections this user may start a syllabus for, minus any already covered."""
    return _uncovered(access.startable_sections(user))


def _requested_section(request) -> Section | None:
    """A section picked elsewhere (the compliance dashboard's Start link), if the user may start it."""
    pk = request.GET.get("section", "")
    if not pk.isdigit():
        return None
    section = _my_sections(request.user).filter(pk=pk).first()
    return section


def _with_roles(user, syllabi) -> list:
    """Mark each syllabus with what the user can do and, if it isn't theirs, why they can see it."""
    out = []
    for s in syllabi:
        s.may_publish = access.can_publish(user, s)
        s.may_share = access.can_share(user, s)
        s.access_note = ""
        if s.owner_id != user.pk:
            owner = s.owner.get_full_name() or s.owner.get_username()
            if access.is_instructor_of_record(user, s):
                s.access_note = f"You teach this too. Owner: {owner}"
            else:
                grant = access._syllabus_grant(user, s)
                level = grant.get_level_display().lower() if grant else "edit"
                ends = f", until {grant.expires:%b} {grant.expires.day}" if grant and grant.expires else ""
                s.access_note = f"Shared with you ({level}{ends}). Owner: {owner}"
        out.append(s)
    return out


def _my_page(request, form, status=200, requested=None):
    user = request.user
    syllabi = _with_roles(user, _my_syllabi(user))
    published_uuid = request.GET.get("published", "")
    just_published = next((s for s in syllabi if str(s.uuid) == published_uuid), None)
    return render(
        request,
        "syllabrary/my_syllabi.html",
        {
            "syllabi": syllabi,
            "just_published": just_published,
            "setup": setup_checklist.progress() if user.is_staff else None,
            "section_groups": _by_term(form),
            "form": form,
            "has_sections": form.fields["sections"].queryset.exists(),
            "can_copy": "start_from" in form.fields,
            "requested": requested,
            "area_departments": access.area_departments(user) if not user.is_staff else [],
            "copy_term": _copy_term_offer(user),
        },
        status=status,
    )


def _copy_term_offer(user) -> dict | None:
    """The terms "Copy a whole term" would suggest, when it has something to copy."""
    if not bulk_copy.available(user):
        return None
    source, target = bulk_copy.default_terms(user)
    return {"from": source, "to": target}


def _by_term(form) -> list[tuple[str, list]]:
    """The section checkboxes grouped under their term, newest term first."""
    if "sections" not in form.fields:
        return []
    terms = {s.pk: s.term.name for s in form.fields["sections"].queryset.select_related("term")}
    groups: dict[str, list] = {}
    for cb in form["sections"]:
        groups.setdefault(terms.get(int(str(cb.data["value"])), ""), []).append(cb)
    return list(groups.items())


def _my_syllabi(user):
    return (
        access.my_syllabi(user)
        .select_related("course", "term", "owner", "copied_from__term", "copied_from__course")
        .prefetch_related("sections")
        .order_by(*term_order("term"), "course__subject", "course__number")
    )


def _prior(user, requested=None) -> list:
    """Earlier syllabi offered under "Start from": the user's own list, plus,
    for a section picked on the dashboard, other syllabi of that course they can edit."""
    prior = list(_my_syllabi(user))
    if requested is not None:
        seen = {s.pk for s in prior}
        more = (
            access.editable_syllabi(user)
            .filter(course=requested.course)
            .exclude(pk__in=seen)
            .select_related("course", "term", "owner")
            .prefetch_related("sections")
            .order_by(*term_order("term"))[:20]
        )
        prior.extend(more)
    return prior


def _start_form(request, data=None):
    """On "My syllabi" the section list holds the user's own teaching sections
    (plus one picked on the dashboard); a department editor's whole area would
    be too long a list. Any section the user may start is accepted."""
    user = request.user
    requested = _requested_section(request)
    if data is None:
        shown = _my_sections(user).filter(instructors__user=user)
        if requested is not None:
            shown = _uncovered(Section.objects.filter(Q(pk__in=shown.values("pk")) | Q(pk=requested.pk)))
        form = StartSyllabusForm(queryset=shown, prior=_prior(user, requested))
        if requested is not None:
            form.initial["sections"] = [requested.pk]
        else:
            only = list(shown.values_list("pk", flat=True)[:2])
            if len(only) == 1:
                form.initial["sections"] = only
    else:
        form = StartSyllabusForm(data, queryset=_my_sections(user), prior=_prior(user, requested))
    return form, requested


@login_required
def my_syllabi(request):
    form, requested = _start_form(request)
    return _my_page(request, form, requested=requested)


@login_required
@require_POST
def start(request):
    form, requested = _start_form(request, request.POST)
    if not form.is_valid():
        return _my_page(request, form, status=400, requested=requested)
    sections = list(form.cleaned_data["sections"])
    first = sections[0]
    choice = form.cleaned_data.get("start_from", StartSyllabusForm.BLANK)
    source = None
    if isinstance(choice, Syllabus):
        source = choice
    elif choice == StartSyllabusForm.PREVIOUS:
        # The new owner's own earlier syllabus for the course, else any the user can edit.
        owner = access.owner_for(sections, request.user)
        earlier = access.editable_syllabi(request.user).filter(course=first.course).exclude(term=first.term)
        source = earlier.filter(owner=owner).order_by(*term_order("term")).first()
        source = source or earlier.order_by(*term_order("term")).first()
        if source is None and form.prior:
            messages.info(
                request,
                f"There is no earlier {first.course.subject} {first.course.number} syllabus to copy, "
                "so this one starts from the template.",
            )
    syllabus = _create(request, sections, source)
    if syllabus is None:
        return redirect("syllabrary:my_syllabi")
    return _to_first_step(syllabus)


def _to_first_step(syllabus):
    steps = list(syllabus.template.sections.all())
    first = _first_editable(steps)
    if first is None:
        return redirect("syllabrary:review", uuid=syllabus.uuid)
    return redirect("syllabrary:edit_step", uuid=syllabus.uuid, step=first)


def instructor_text(syllabus, template_section) -> str:
    """Starting text for an "Instructor information" section: the instructors' names from the schedule.

    Emails are copied in only when the site shows instructor emails publicly;
    otherwise they stay private and each instructor adds their own.
    """
    people = syllabus.instructors()
    if not people:
        return ""
    show = SiteSettings.load().show_instructor_emails
    if template_section.formatted:
        parts = []
        for p in people:
            line = f"<strong>{escape(p.name)}</strong>"
            if show and p.email:
                line += f'<br>Email: <a href="mailto:{escape(p.email)}">{escape(p.email)}</a>'
            parts.append(f"<p>{line}</p>")
        return richtext.clean("".join(parts))
    return "\n".join(f"{p.name}, {p.email}" if show and p.email else p.name for p in people)


INSTRUCTOR_KEYS = {"instructor_info", "instructor", "instructor_information"}


def _prefill_instructor(syllabus) -> None:
    for s in syllabus.template.sections.all():
        if s.locked or s.key not in INSTRUCTOR_KEYS:
            continue
        if richtext.is_blank(syllabus.content.get(s.key, "")):
            text = instructor_text(syllabus, s)
            if text:
                syllabus.content[s.key] = text
                syllabus.save(update_fields=["content", "updated"])


def _create(request, sections, source=None, quiet=False):
    """Create a syllabus for sections, copying content from source if given.

    quiet leaves out the "Copied from..." notes, for bulk copies that report in one list.
    """
    first = sections[0]
    if source is not None and len({s.course_id for s in sections}) > 1:
        # Cross-listed: keep the source's course as the syllabus's own course when it is one of them.
        first = next((s for s in sections if s.course_id == source.course_id), first)
    template = SyllabusTemplate.default()
    if template is None:
        messages.error(request, "No syllabus template exists yet. Ask an administrator to create one.")
        return None
    content = dict(source.content) if source else {}
    other_course = source is not None and source.course_id != first.course_id
    if other_course:
        # Catalog text belongs to the old course; the new course's own text fills these in below.
        for key in Syllabus.CATALOG_FIELDS:
            content.pop(key, None)
    owner = access.owner_for(sections, request.user)
    syllabus = Syllabus(
        course=first.course,
        term=first.term,
        template=template,
        owner=owner,
        content=content,
        copied_from=source,
    )
    syllabus.apply_starting_text()
    syllabus.content.setdefault("description", first.course.description)
    syllabus.save()
    syllabus.sections.set(sections)
    _prefill_instructor(syllabus)
    audit.record(
        "syllabus.created",
        request,
        obj=syllabus,
        copied_from=source.pk if source else "-",
        owner=owner.get_username(),
    )
    if quiet:
        return syllabus
    if owner != request.user:
        name = owner.get_full_name() or owner.get_username()
        messages.info(request, f"This syllabus belongs to {name}, the instructor of record. It is in their My syllabi.")
    if other_course:
        messages.info(
            request,
            f"Copied from the {source.course.subject} {source.course.number} syllabus for {source.term.name}. "
            f"The course description and learning outcomes come from {first.course.subject} "
            f"{first.course.number}. Check each step, especially dates and the schedule.",
        )
    elif source:
        messages.info(
            request,
            f"Copied from the {source.term.name} syllabus. Check each step, especially dates and the schedule.",
        )
    return syllabus


@login_required
def copy_forward(request, uuid):
    """Copy an earlier syllabus to sections of the same course in another term."""
    source = _editable(request, uuid)
    courses = [c.pk for c in source.courses()]  # more than one for a cross-listed class
    queryset = _my_sections(request.user).filter(course__in=courses).exclude(term=source.term)
    form = CopyForwardForm(request.POST or None, queryset=queryset)
    if request.method == "POST" and form.is_valid():
        syllabus = _create(request, list(form.cleaned_data["sections"]), source)
        if syllabus is None:
            return redirect("syllabrary:my_syllabi")
        return _to_first_step(syllabus)
    return render(
        request,
        "syllabrary/copy_forward.html",
        {
            "source": source,
            "form": form,
            "has_sections": queryset.exists(),
        },
        status=400 if form.errors else 200,
    )


def _term_from(request, key, terms):
    code = request.POST.get(key) if request.method == "POST" else request.GET.get(key)
    return bulk_copy.find_term(code or "", terms)


@login_required
def copy_term(request):
    """Copy all of the user's syllabi from one term into their sections in another (see bulk_copy.py)."""
    user = request.user
    sources = bulk_copy.source_terms(user)
    targets = bulk_copy.target_terms(user)
    default_from, default_to = bulk_copy.default_terms(user)
    source_term = _term_from(request, "from", sources)
    target_term = _term_from(request, "to", targets)
    data = request.POST if request.method == "POST" else request.GET
    separate = data.get("separate") == "1"
    context = {
        "sources": sources,
        "targets": targets,
        "chosen_from": source_term or default_from,
        "chosen_to": target_term or default_to,
        "separate": separate,
        "plan": None,
        "results": None,
        "error": "",
    }
    asked = "from" in data or "to" in data
    if asked and (source_term is None or target_term is None):
        context["error"] = "Pick a term to copy from and a term to copy into."
    elif asked and source_term == target_term:
        context["error"] = "Pick two different terms."
    elif asked:
        plan = bulk_copy.build(user, source_term, target_term, separate=separate)
        context["plan"] = plan
        if request.method == "POST":
            chosen = plan.selected(request.POST.getlist("copy"))
            if not chosen:
                context["error"] = "Tick at least one syllabus to copy."
            else:
                made = []
                for item in chosen:
                    syllabus = _create(request, item.sections, item.source, quiet=True)
                    if syllabus is None:  # no template yet; _create said so
                        break
                    made.append((item, syllabus))
                audit.record(
                    "syllabus.bulk_copied",
                    request,
                    from_term=source_term.code,
                    to_term=target_term.code,
                    created=len(made),
                    not_chosen=len(plan.copies) - len(chosen),
                    no_earlier_syllabus=len(plan.no_source),
                )
                context["results"] = made
                context["plan"] = bulk_copy.build(user, source_term, target_term, separate=separate)
    status = 400 if context["error"] and request.method == "POST" else 200
    return render(request, "syllabrary/copy_term.html", context, status=status)


def help_page(request):
    """Short "How do I..." answers for faculty. Public, so it can be linked from anywhere."""
    site = SiteSettings.load()
    return render(request, "syllabrary/help.html", {"topics": faculty_help.topics(" ".join(faculty_help.TOPICS), site)})


def quick_start(request):
    """A one-page, printable faculty quick start."""
    return render(request, "syllabrary/quick_start.html", {"host": request.get_host()})


@login_required
def edit_step(request, uuid, step):
    syllabus = _editable(request, uuid)
    steps = list(syllabus.template.sections.all())
    if not 1 <= step <= len(steps):
        raise Http404
    current = steps[step - 1]

    if request.method == "POST" and not current.locked:
        form = SectionAnswerForm(request.POST, template_section=current)
        if form.is_valid():
            syllabus.content[current.key] = form.cleaned_data["answer"]
            syllabus.save(update_fields=["content", "updated"])
            audit.record("syllabus.edited", request, obj=syllabus, section=current.key)
    else:
        initial = syllabus.answer(current)
        if current.key not in syllabus.content:
            initial = syllabus.starting_text(current)
        form = SectionAnswerForm(initial={"answer": initial}, template_section=current)

    if request.method == "POST":
        action = request.POST.get("action", "next")
        if action == "back" and step > 1:
            # Locked sections need nothing from the instructor, so Back and Next pass over them.
            back = _first_editable(steps, step - 1, -1) or step - 1
            return redirect("syllabrary:edit_step", uuid=uuid, step=back)
        if action == "save":
            messages.success(request, "Draft saved.")
            next_url = safe_next(request)
            if next_url:
                return redirect(next_url)
            return redirect("syllabrary:edit_step", uuid=uuid, step=step)
        nxt = _first_editable(steps, step + 1) if action != "review" else None
        if nxt:
            return redirect("syllabrary:edit_step", uuid=uuid, step=nxt)
        return redirect("syllabrary:review", uuid=uuid)

    return render(
        request,
        "syllabrary/edit_step.html",
        {
            "syllabus": syllabus,
            "steps": steps,
            "step": step,
            "current": current,
            "shared": syllabus.locked_shared(current),
            "form": form,
            "is_last": _first_editable(steps, step + 1) is None,
            "can_skip_to_review": not syllabus.missing_required(),
            **_progress(syllabus, steps),
        },
    )


@login_required
def review(request, uuid):
    syllabus = _editable(request, uuid)
    steps = list(syllabus.template.sections.all())
    missing = syllabus.missing_required()
    revising = syllabus.status == Syllabus.Status.PUBLISHED
    has_changes = syllabus.has_unpublished_changes() if revising else True
    may_publish = access.can_publish(request.user, syllabus)
    approver = access.can_approve(request.user, syllabus)
    # Someone who can approve publishes directly; everyone else submits when review is on.
    require_review = SiteSettings.load().require_review and not approver
    if request.method == "POST":
        note = request.POST.get("change_note", "").strip()[:500] or (syllabus.change_note if approver else "")
        if not may_publish:
            raise PermissionDenied
        if missing:
            messages.error(request, "Complete the required sections before submitting.")
        elif not has_changes:
            messages.info(request, "Nothing has changed since the published version.")
            return redirect("syllabrary:my_syllabi")
        else:
            if require_review and revising:
                syllabus.revision_submitted_at = timezone.now()
                syllabus.change_note = note
                syllabus.save(update_fields=["revision_submitted_at", "change_note", "updated"])
                audit.record("syllabus.changes_submitted", request, obj=syllabus)
                messages.success(
                    request,
                    "Changes submitted for review. The current version stays public until they are approved.",
                )
            elif require_review:
                syllabus.status = Syllabus.Status.SUBMITTED
                syllabus.change_note = note
                syllabus.save(update_fields=["status", "change_note", "updated"])
                audit.record("syllabus.submitted", request, obj=syllabus)
                messages.success(request, "Submitted for review. It will appear publicly once approved.")
            else:
                version = syllabus.publish(note=note, by=request.user)
                audit.record("syllabus.published", request, obj=syllabus, version=version.number if version else "")
                if revising:
                    messages.success(
                        request,
                        f"Published version {version.number}. Earlier versions stay available in the version history.",
                    )
                else:
                    messages.success(request, "Published. Your syllabus is now public.")
                return redirect(f"{reverse('syllabrary:my_syllabi')}?published={syllabus.uuid}#just-published")
            return redirect("syllabrary:my_syllabi")
    return render(
        request,
        "syllabrary/review.html",
        {
            "syllabus": syllabus,
            "steps": steps,
            "missing": missing,
            "may_publish": may_publish,
            "require_review": require_review,
            "approving": approver and SiteSettings.load().require_review,
            "revising": revising,
            "has_changes": has_changes,
            "current": syllabus.current_version() if revising else None,
            "changes": compare(syllabus.current_version().blocks, syllabus.snapshot(), include_private=True)
            if revising and has_changes
            else [],
            "blocks": [(s, syllabus.parts(s)) for s in steps],
            "step_numbers": {s.pk: i for i, s in enumerate(steps, start=1)},
            **_progress(syllabus, steps),
        },
    )


@login_required
def discard(request, uuid):
    """Delete a syllabus that was never published, or throw away unpublished changes.

    Published versions are an archive and are never deleted here: for a
    published syllabus only the working copy goes back to the current version.
    """
    syllabus = _editable(request, uuid, need=access.can_publish)
    published = syllabus.versions.exists() or syllabus.status == Syllabus.Status.PUBLISHED
    if published and not syllabus.has_unpublished_changes() and not syllabus.revision_submitted_at:
        messages.info(request, "There are no unpublished changes to discard.")
        return redirect("syllabrary:my_syllabi")
    if request.method == "POST":
        if not request.POST.get("confirm"):
            messages.error(request, "Tick the box to confirm.")
            return redirect("syllabrary:discard", uuid=uuid)
        if published:
            current = syllabus.current_version() or syllabus.versions.order_by("-number").first()
            syllabus.content = dict(current.content)
            syllabus.revision_submitted_at = None
            syllabus.change_note = ""
            syllabus.save(update_fields=["content", "revision_submitted_at", "change_note", "updated"])
            audit.record("syllabus.changes_discarded", request, obj=syllabus, back_to_version=current.number)
            messages.success(request, f"Changes discarded. Your syllabus is back to version {current.number}.")
        else:
            name = str(syllabus)
            audit.record("syllabus.draft_deleted", request, obj=syllabus)
            syllabus.delete()
            messages.success(
                request, f"Draft deleted: {name}. You can start it again below, from the template or a copy."
            )
        return redirect("syllabrary:my_syllabi")
    return render(
        request,
        "syllabrary/discard.html",
        {
            "syllabus": syllabus,
            "published": published,
            "current": syllabus.current_version() if published else None,
        },
    )


# --- Administration ---------------------------------------------------------------


@staff_member_required
def import_schedule(request):
    form = ScheduleImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        run = sync_runs.start(ScheduleSyncRun.UPLOAD, adapter="csv", username=request.user.get_username())
        try:
            result = import_uploaded(
                form.cleaned_data["terms"], form.cleaned_data["sections"], allow_drop=form.cleaned_data["allow_drop"]
            )
        except ImportError_ as e:
            sync_runs.finish(run, error=str(e), request=request)
            form.add_error(None, str(e))
        else:
            sync_runs.finish(run, result, terms=result.term_codes, request=request)
            audit.record(
                "schedule.imported",
                request,
                terms=result.terms,
                sections=result.sections,
                dropped=result.dropped,
                held_back=result.held_back,
            )
            messages.success(
                request,
                f"Imported {result.terms} terms and {result.sections} sections: {result.new} new, "
                f"{result.changed} changed, {result.dropped} no longer listed.",
            )
            for warning in result.warnings:
                messages.warning(request, warning)
            # The Connections page posts its upload form here and asks to come back.
            return redirect(safe_next(request) or reverse("syllabrary:import_schedule"))
    return render(
        request,
        "syllabrary/import.html",
        {
            "automatic": sync_runs.automatic_sync_on(),
            "source": sync_runs.source_label(settings.SIS_ADAPTER),
            "form": form,
            "files": columns.FILES,
            "date_format": columns.DATE_FORMAT,
            "code_chars": columns.CODE_CHARS_HELP,
            "directory": directory.status(),
            "departments": departments.status(),
        },
    )


@staff_member_required
def schedule_sync(request):
    """When the schedule last came in from the SIS, whether it worked, what changed, and when it runs next."""
    if not sync_runs.automatic_sync_on():
        return redirect("syllabrary:import_schedule")
    runs = ScheduleSyncRun.objects.all()
    last_sync = runs.filter(kind=ScheduleSyncRun.SYNC).first()
    # The changes come from the last sync or upload that got as far as saving.
    shown = (
        runs.exclude(kind=ScheduleSyncRun.DOWNLOAD)
        .filter(status__in=[ScheduleSyncRun.OK, ScheduleSyncRun.WARNING])
        .first()
    )
    changes = {"new": [], "changed": [], "dropped": []}
    for c in shown.changes if shown else []:
        changes.setdefault(c.get("what", "changed"), []).append(c)
    saved_terms = sync_runs.saved_banner_terms()
    return render(
        request,
        "syllabrary/schedule_sync.html",
        {
            "last_sync": last_sync,
            "shown": shown,
            "changes": changes,
            "next": sync_runs.next_run(),
            "source": sync_runs.source_label(settings.SIS_ADAPTER),
            "saved_terms": saved_terms,
            "last_refresh": runs.exclude(refresh_status="").first() if saved_terms else None,
            "history": runs[:20],
            "sync_time_set": sync_runs.sync_time() is not None,
            "directory": directory.status(),
            "departments": departments.status(),
        },
    )


@staff_member_required
def instructor_directory(request):
    """The IT department's instructor directory: its status, and the instructors an administrator needs to match."""
    if request.method == "POST":
        return _directory_action(request)
    return render(
        request,
        "syllabrary/directory.html",
        {
            "directory": directory.status(),
            "review": directory.review(),
            "history": DirectoryRefresh.objects.all()[:10],
            "match_by_name": settings.INSTRUCTOR_DIRECTORY_MATCH_BY_NAME,
        },
    )


def _directory_action(request):
    action = request.POST.get("action", "")
    back = redirect("syllabrary:instructor_directory")
    if action == "refresh":
        if not directory_configured():
            messages.error(request, "No instructor directory is set up yet. See the steps below.")
            return back
        run = directory.refresh(trigger="page", username=request.user.get_username(), request=request)
        if run.status == DirectoryRefresh.FAILED:
            messages.error(request, f"The directory could not be read: {run.error}")
        else:
            messages.success(
                request,
                f"Directory refreshed: {run.rows} people read, {run.linked} more instructors matched, "
                f"{run.emails_updated} emails updated.",
            )
            for warning in run.warnings:
                messages.warning(request, warning)
        return back
    instructor = get_object_or_404(Instructor, pk=request.POST.get("instructor") or 0)
    if action == "match":
        wanted = (request.POST.get("institution_id") or "").strip()
        person = DirectoryPerson.objects.filter(active=True, institution_id=wanted).first() if wanted else None
        if person is None:
            messages.error(
                request,
                f"No one in the directory has the instructor ID {wanted or '(blank)'}. Check the ID and try again.",
            )
            return back
        directory.link_by_hand(instructor, person, request)
        messages.success(request, f"{instructor.name} is now matched to {person}.")
    elif action == "not_listed":
        directory.mark_not_in_directory(instructor, request)
        messages.success(request, f"{instructor.name} is marked as not in the directory. Refreshes leave this alone.")
    elif action == "reset":
        directory.allow_automatic(instructor, request)
        messages.success(request, f"{instructor.name} will be matched automatically again.")
    elif action == "confirm":
        if instructor.directory_person is None:
            raise Http404
        directory.link_by_hand(instructor, instructor.directory_person, request)
        messages.success(request, f"Confirmed: {instructor.name} is {instructor.directory_person}.")
    else:
        raise Http404
    return back


@staff_member_required
def get_started(request):
    """A checklist for setting up a new site, with a link to each place to do it."""
    site = SiteSettings.load()
    if request.method == "POST":
        skip = request.POST.get("action") == "skip_lms"
        if site.lms_setup_skipped != skip:
            site.lms_setup_skipped = skip
            site.save(update_fields=["lms_setup_skipped"])
            audit.record("setup.lms_skipped" if skip else "setup.lms_unskipped", request)
        return redirect("syllabrary:get_started")
    return render(request, "syllabrary/get_started.html", {"site": site, **setup_checklist.progress()})


@staff_member_required
def import_template(request, name):
    """A CSV template: the header row and two fictional example rows."""
    if name not in columns.FILES:
        raise Http404
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns.names(name), lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(columns.EXAMPLE_ROWS[name])
    response = HttpResponse(out.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response
