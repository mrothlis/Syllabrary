"""The Connections pages: every connection on one page, one page per connection, and the data map."""

from __future__ import annotations

import csv
import io
from functools import wraps

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from integrations.directory.base import DirectoryError
from integrations.directory.file_source import MAX_BYTES, CSVSource
from integrations.models import LTIPlatform
from integrations.sis import columns

from . import alerts, audit, connections, datamap, department_views, departments, directory, health_views
from . import connection_settings as conf
from .forms import ScheduleImportForm
from .models import DepartmentRefresh, DirectoryRefresh

# --- Who may use these pages ------------------------------------------------------------------


def connections_required(view):
    """Superusers, and administrators with the "Can see and manage connections" permission."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not conf.may_manage(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped


# --- Forms -------------------------------------------------------------------------------------


class DirectoryUploadForm(forms.Form):
    file = forms.FileField(
        label="Directory CSV file",
        help_text="A CSV file with a header row and one row per instructor, using the column names set below. "
        "UTF-8, at most 20 MB.",
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,text/csv"}),
    )
    allow_drop = forms.BooleanField(
        label="Mark people missing from this file as having left, even if many are missing",
        required=False,
        help_text="Leave unticked unless the file really is everyone. Without it, a file that leaves out more "
        "than a fifth of the people keeps them as they are and you see a warning.",
    )


class UploadedCSV(CSVSource):
    """A directory CSV file an administrator uploaded on the Connections page."""

    name = "upload"
    label = "an uploaded CSV file"

    def __init__(self, data: bytes, filename: str):  # no server location to read
        self.data = data
        self.location = filename
        self.auth_header = ""
        self.opener = None

    def describe(self) -> str:
        return f"uploaded file {self.location}"

    def read(self):
        return self.parse(self.data)


class PlatformMappingForm(forms.ModelForm):
    """The parts of an LTI connection an administrator adjusts: on or off, and how courses map to sections."""

    class Meta:
        model = LTIPlatform
        fields = ["active", "mapping_source", "mapping_pattern", "mapping_term_source", "mapping_term"]
        labels = {
            "active": "This LTI connection is on",
            "mapping_source": "Launch value with the section ID",
            "mapping_pattern": "Pattern",
        }


# --- Pages --------------------------------------------------------------------------------------


@connections_required
def home(request):
    """Every connection, its status, its last run, and what can be done about it."""
    items = connections.all_connections(request)
    counts = {s: sum(1 for c in items if c.status == s) for s in (connections.OK, connections.WARN, connections.FAIL)}
    return render(
        request,
        "syllabrary/connections.html",
        {"connections": items, "counts": counts, "is_superuser": request.user.is_superuser},
    )


@connections_required
def connection(request, key):
    if key not in connections.KEYS:
        raise Http404
    if request.method == "POST":
        return _post(request, key)
    return _page(request, key)


def _page(request, key, form=None, upload_form=None, platform_forms=None, status=200):
    c = connections.get(key, request)
    jobs = connections.jobs()[1] if key == "jobs" else []
    settings_form = form or conf.build_form(key, request.user)
    current = conf.current(key, request.user)
    context = {
        "c": c,
        "jobs": jobs,
        "form": settings_form,
        "current": current,
        "read_only": [x for x in current if not x.can_edit],
        "setting_rows": [
            (settings_form[x.setting.name], x if x.overridden else None)
            for x in current
            if x.setting.name in settings_form.fields
        ],
        "reset_names": [x.setting.name for x in current if x.overridden and x.can_edit],
        "docs_url": settings.DOCS_URL,
        "server_only": conf.server_only(key),
        "changes": connections.recent_changes(key),
        "is_superuser": request.user.is_superuser,
    }
    if "schedule" in c.uploads:
        context["schedule_form"] = ScheduleImportForm(prefix=None)
        context["csv_files"] = columns.FILES
    if "directory" in c.uploads:
        context["upload_form"] = upload_form or DirectoryUploadForm()
    if "departments" in c.uploads:
        from integrations.departments.base import field_map

        context["department_columns"] = field_map()
    if key == "lms":
        platforms = c.extra["platforms"]
        given = platform_forms or {}
        context["platforms"] = [
            (p, given.get(p.pk) or PlatformMappingForm(instance=p, prefix=f"p{p.pk}")) for p in platforms
        ]
    return render(request, "syllabrary/connection.html", context, status=status)


def _post(request, key):
    action = request.POST.get("action", "")
    back = redirect(reverse("syllabrary:connection", args=[key]))
    if action == "save":
        form = conf.build_form(key, request.user, request.POST)
        if not form.fields:
            raise PermissionDenied
        if form.is_valid():
            changed = conf.save_form(form, request)
            if not form.errors:
                if changed:
                    messages.success(request, f"Saved: {', '.join(changed)}. The change is in the audit trail.")
                else:
                    messages.info(request, "Nothing changed.")
                return redirect(reverse("syllabrary:connection", args=[key]) + "#settings")
        messages.error(request, "Some settings weren't saved. See the notes next to them.")
        return _page(request, key, form=form, status=400)
    if action == "reset":
        s = conf.reset(request.POST.get("name", ""), request)
        if s is None:
            raise PermissionDenied
        messages.success(request, f"{s.label} is back to the server setting.")
        return redirect(reverse("syllabrary:connection", args=[key]) + f"#setting-{s.name}")
    if action == "run":
        _run(request, key, request.POST.get("what", ""))
        return back
    if action == "upload_directory" and key == "directory":
        return _upload_directory(request, key)
    if action == "upload_departments" and key == "departments":
        return _upload_departments(request, key)
    if action == "platform" and key == "lms":
        return _save_platform(request, key)
    raise Http404


def _run(request, key: str, what: str) -> None:
    """Run now. Only the actions the connection offers right now, so nothing slow or unsafe runs here."""
    c = connections.get(key, request)
    offered = {a.key: a for a in c.actions}
    if key == "jobs":
        offered = {j.action.key: j.action for j in connections.jobs()[1] if j.action}
    action = offered.get(what)
    if action is None or not action.available:
        messages.error(request, action.reason if action else "That can't be run from this page.")
        return
    outcome = "ok"
    if what == "sync":
        out = io.StringIO()
        try:
            call_command(
                "sync_sis", force=True, no_download=True, by=request.user.get_username(), stdout=out, stderr=out
            )
        except CommandError as exc:
            outcome = "failed"
            messages.error(request, f"The sync stopped: {exc}")
        else:
            lines = [line for line in out.getvalue().splitlines() if line.strip()]
            messages.success(request, lines[0] if lines else "Synced.")
            for line in lines[1:6]:
                messages.info(request, line)
    elif what == "refresh":
        run = directory.refresh(trigger="page", username=request.user.get_username(), request=request)
        if run.status == DirectoryRefresh.FAILED:
            outcome = "failed"
            messages.error(request, f"The directory could not be read: {run.error}")
        else:
            messages.success(
                request,
                f"Directory refreshed: {run.rows} people read, {run.linked} more instructors matched, "
                f"{run.emails_updated} emails updated.",
            )
    elif what == "refresh_departments":
        run = departments.refresh(trigger="page", username=request.user.get_username(), request=request)
        if run.status == DepartmentRefresh.FAILED:
            outcome = "failed"
        department_views._report(request, run)
    elif what == "check_health":
        result = alerts.run(send=True)
        if result.problems:
            outcome = "problems"
            messages.warning(
                request,
                f"Checked: {len(result.problems)} problem(s): " + "; ".join(p.title for p in result.problems) + ".",
            )
        else:
            messages.success(request, "Checked: no problems found.")
        if result.sent:
            messages.info(request, f"Alerts emailed to {result.recipients} address(es).")
    elif what == "test_email":
        health_views.email_test_to(request)
    else:
        raise Http404
    audit.record("connection.run", request, connection=key, action=what, outcome=outcome)


def _upload_directory(request, key):
    form = DirectoryUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return _page(request, key, upload_form=form, status=400)
    upload = form.cleaned_data["file"]
    if upload.size > MAX_BYTES:
        form.add_error("file", f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
        return _page(request, key, upload_form=form, status=400)
    source = UploadedCSV(upload.read(), upload.name[:100])
    try:
        source.read()  # check it before anything is saved
    except DirectoryError as exc:
        form.add_error("file", str(exc))
        return _page(request, key, upload_form=form, status=400)
    run = directory.refresh(
        trigger="upload",
        username=request.user.get_username(),
        allow_drop=form.cleaned_data["allow_drop"],
        request=request,
        source=source,
    )
    audit.record("connection.upload", request, connection=key, file=upload.name[:100], rows=run.rows, status=run.status)
    if run.status == DirectoryRefresh.FAILED:
        messages.error(request, f"Nothing was saved: {run.error}")
    else:
        messages.success(
            request,
            f"Directory uploaded: {run.rows} people read ({run.added} new, {run.changed} changed, {run.deactivated} "
            f"left), {run.linked} more instructors matched, {run.emails_updated} emails updated.",
        )
        for warning in run.warnings:
            messages.warning(request, warning)
    return redirect(reverse("syllabrary:connection", args=[key]))


def _upload_departments(request, key):
    """The same CSV as on the Departments page: it fills gaps only, and choices made there win."""
    f = request.FILES.get("file")
    if f is None:
        messages.error(request, "Choose a CSV file to upload.")
    elif f.size > department_views.MAX_UPLOAD:
        messages.error(request, "That file is larger than 5 MB; is it the right one?")
    else:
        run = departments.upload(f.read(), request)
        audit.record("connection.upload", request, connection=key, file=f.name[:100], rows=run.rows, status=run.status)
        department_views._report(request, run)
    return redirect(reverse("syllabrary:connection", args=[key]) + "#upload-heading")


def _save_platform(request, key):
    platform = get_object_or_404(LTIPlatform, pk=request.POST.get("platform") or 0)
    before = {f: getattr(platform, f) for f in PlatformMappingForm.Meta.fields}
    form = PlatformMappingForm(request.POST, instance=platform, prefix=f"p{platform.pk}")
    if not form.is_valid():
        messages.error(request, f"{platform.name} wasn't saved. See the notes next to the fields.")
        return _page(request, key, platform_forms={platform.pk: form}, status=400)
    form.save()
    changed = [f for f in PlatformMappingForm.Meta.fields if before[f] != getattr(platform, f)]
    for f in changed:
        audit.record(
            "connection.setting_changed",
            request,
            obj=platform,
            connection="lms",
            setting=f"LTIPlatform.{f}",
            old=str(before[f])[:200],
            new=str(getattr(platform, f))[:200],
        )
    messages.success(request, f"Saved {platform.name}." if changed else "Nothing changed.")
    return redirect(reverse("syllabrary:connection", args=[key]) + f"#platform-{platform.pk}")


@connections_required
def data_map(request):
    focus_connection = request.GET.get("connection", "")
    focus_record = request.GET.get("record", "")
    systems = datamap.systems()
    if focus_connection not in {s.key for s in systems}:
        focus_connection = ""
    if focus_record not in datamap.RECORDS:
        focus_record = ""
    shown = []
    for s in systems:
        rows = s.mappings
        if focus_connection and s.key != focus_connection:
            continue
        if focus_record:
            rows = [m for m in rows if focus_record in m.records]
        if rows:
            shown.append((s, rows))
    return render(
        request,
        "syllabrary/data_map.html",
        {
            "picture": datamap.overview(focus_connection, focus_record),
            "tables": shown,
            "focus_connection": focus_connection,
            "focus_record": focus_record,
            "focus_title": datamap.RECORDS[focus_record][0] if focus_record else "",
            "focus_system": next((s.title for s in systems if s.key == focus_connection), ""),
            "systems": systems,
        },
    )


@connections_required
def data_map_csv(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="syllabrary-data-map.csv"'
    response.write("﻿")
    writer = csv.writer(response)
    for row in datamap.rows_for_csv():
        writer.writerow([("'" + c) if c[:1] in ("=", "+", "-", "@") else c for c in row])
    return response
