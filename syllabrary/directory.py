"""The instructor directory: save the IT department's table, match it to the schedule, and use it at sign-in.

The class schedule names instructors, but a public class search may not give
their real SIS ID or their email. IT staff provide a table (a CSV file, a
JSON address or a read-only database view; see integrations/directory) with
each instructor's ID, email and the value single sign-on sends. A refresh:

1. reads the table and saves it as DirectoryPerson rows (rows that leave the
   table are marked inactive, never deleted; a table that suddenly lost most
   of its rows is not trusted, like the schedule sync's drop guard);
2. matches each schedule instructor to a row: by instructor ID when the SIS
   gives real IDs, else by email, else by name when the name is unique on both
   sides (INSTRUCTOR_DIRECTORY_MATCH_BY_NAME). Anything else is left for an
   administrator on the Instructor directory page. Matches made or refused by
   an administrator are never changed by a refresh;
3. copies the directory's email to matched instructors
   (INSTRUCTOR_DIRECTORY_UPDATE_EMAILS);
4. records the run for the Schedule sync page and the audit trail.

Single sign-on (syllabrary/sso.py) then finds an instructor through the
directory row whose sign-in ID, instructor ID or email matches what the
institutional service sent.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from integrations.directory.base import DirectoryError, DirectoryRow
from integrations.directory.registry import configured, get_source

from . import audit
from . import connection_settings as conf
from .management.commands.import_instructor_emails import name_key
from .models import DirectoryPerson, DirectoryRefresh, Instructor, Term
from .sync import DROP_GUARD_MIN, DROP_GUARD_SHARE

FIELDS = ["email", "sso_id", "first_name", "last_name", "name"]
AUTO = {"", "id", "email", "name"}  # links a refresh may set
FIXED = {"manual", "none"}  # links only an administrator sets


@dataclass
class Result:
    rows: int = 0
    added: int = 0
    changed: int = 0
    deactivated: int = 0
    held_back: int = 0
    linked: int = 0
    emails_updated: int = 0
    unmatched: int = 0
    ambiguous: int = 0
    warnings: list[str] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)


# --- Saving the table -------------------------------------------------------------------


def save_rows(rows: list[DirectoryRow], allow_drop: bool = False, result: Result | None = None) -> Result:
    """Bring DirectoryPerson up to date with what the source returned."""
    result = result or Result()
    result.rows = len(rows)
    now = timezone.now()
    with transaction.atomic():
        existing = {p.institution_id: p for p in DirectoryPerson.objects.all()}
        active_before = sum(1 for p in existing.values() if p.active)
        new, changed = [], []
        for row in rows:
            values = {f: getattr(row, f) for f in FIELDS}
            person = existing.get(row.institution_id)
            if person is None:
                new.append(
                    DirectoryPerson(
                        institution_id=row.institution_id, first_seen=now, last_seen=now, updated=now, **values
                    )
                )
                result.changes.append({"what": "added", "person": _label(row)})
                continue
            differs = [f for f, v in values.items() if getattr(person, f) != v]
            if differs or not person.active:
                for f, v in values.items():
                    setattr(person, f, v)
                if not person.active:
                    result.changes.append({"what": "back", "person": _label(row)})
                person.active = True
                person.updated = now
                result.changed += 1
                if "email" in differs:
                    result.changes.append({"what": "email", "person": _label(row), "new": row.email})
            person.last_seen = now
            changed.append(person)
        DirectoryPerson.objects.bulk_create(new, batch_size=500)
        DirectoryPerson.objects.bulk_update(changed, [*FIELDS, "active", "last_seen", "updated"], batch_size=500)
        result.added = len(new)

        listed = {r.institution_id for r in rows}
        gone = [p for iid, p in existing.items() if iid not in listed and p.active]
        risky = gone and (not rows or (len(gone) > DROP_GUARD_MIN and len(gone) > DROP_GUARD_SHARE * active_before))
        if risky and not allow_drop:
            result.held_back = len(gone)
            what = "has no rows" if not rows else f"is missing {len(gone)} of the {active_before} people in it before"
            result.warnings.append(
                f"The instructor directory {what}, so nobody was marked as having left. If that is right, run "
                "python manage.py sync_directory --allow-drop. Otherwise ask IT to check the export."
            )
        else:
            for p in gone:
                result.changes.append({"what": "left", "person": str(p)})
            result.deactivated = DirectoryPerson.objects.filter(pk__in=[p.pk for p in gone]).update(
                active=False, updated=now
            )
    return result


def _label(row: DirectoryRow) -> str:
    name = row.name or " ".join(p for p in (row.first_name, row.last_name) if p)
    return f"{name} ({row.institution_id})" if name else row.institution_id


# --- Matching schedule instructors to directory rows ------------------------------------------


def instructor_email(instructor: Instructor) -> str:
    """The instructor's email, or the email the schedule uses as their ID (Banner class search)."""
    if instructor.email:
        return instructor.email.lower()
    return instructor.external_id.lower() if "@" in instructor.external_id else ""


def person_name_keys(person: DirectoryPerson) -> set[str]:
    keys = {name_key(person.name), name_key(f"{person.first_name} {person.last_name}")}
    return {k for k in keys if " " in k}  # a first and last name, not one word


@dataclass
class Match:
    person: DirectoryPerson | None = None
    how: str = ""  # id, email, name
    reason: str = ""  # why there is no match, for the review list
    candidates: list[DirectoryPerson] = field(default_factory=list)

    @property
    def ambiguous(self) -> bool:
        """No safe match, but rows worth an administrator's look."""
        return self.person is None and bool(self.candidates)


class Index:
    """The active directory rows and the schedule's instructors, looked up every way matching needs."""

    def __init__(self, people=None, instructors=None):
        people = list(DirectoryPerson.objects.filter(active=True) if people is None else people)
        self.by_id = {p.institution_id: p for p in people}
        self.by_email: dict[str, list[DirectoryPerson]] = defaultdict(list)
        self.by_name: dict[str, list[DirectoryPerson]] = defaultdict(list)
        for p in people:
            if p.email:
                self.by_email[p.email.lower()].append(p)
            for key in person_name_keys(p):
                self.by_name[key].append(p)
        instructors = list(Instructor.objects.all() if instructors is None else instructors)
        self.instructors_by_name: dict[str, list[Instructor]] = defaultdict(list)
        for i in instructors:
            self.instructors_by_name[name_key(i.name)].append(i)

    def match(self, instructor: Instructor) -> Match:
        person = self.by_id.get(instructor.external_id.strip())
        if person is not None:
            return Match(person, "id")
        email = instructor_email(instructor)
        if email:
            found = self.by_email.get(email, [])
            if len(found) == 1:
                return Match(found[0], "email")
            if len(found) > 1:
                return Match(reason=f"{len(found)} directory rows have the email {email}.", candidates=found)
        key = name_key(instructor.name)
        found = self.by_name.get(key, []) if " " in key else []
        if not found:
            where = "instructor ID, email or name" if email else "instructor ID or name"
            return Match(reason=f"No directory row has this {where}.")
        if len(found) > 1:
            return Match(reason=f"{len(found)} directory rows have the name {instructor.name}.", candidates=found)
        person = found[0]
        if email and person.email and person.email.lower() != email:
            return Match(
                reason=f"The directory row with this name has a different email ({person.email}).", candidates=found
            )
        others = [
            i
            for i in self.instructors_by_name.get(key, [])
            if i.pk != instructor.pk and i.directory_person_id != person.pk
        ]
        if others:
            return Match(reason="More than one instructor in the schedule has this name.", candidates=found)
        if not conf.value("INSTRUCTOR_DIRECTORY_MATCH_BY_NAME"):
            return Match(reason="Only the name matches (matching by name is off).", candidates=found)
        return Match(person, "name")


def link_all(result: Result | None = None) -> Result:
    """Match every instructor a refresh may match, and copy directory emails. Returns the counts."""
    result = result or Result()
    instructors = list(Instructor.objects.select_related("directory_person"))
    index = Index(instructors=instructors)
    outcomes: dict[int, Match] = {}
    with transaction.atomic():
        # Matches by ID and email first, so a name match can see which schedule records they took.
        for by_name in (False, True):
            for inst in instructors:
                if inst.directory_link in FIXED or (inst.pk in outcomes and outcomes[inst.pk].how in ("id", "email")):
                    continue
                current = inst.directory_person
                if current is not None and current.active and inst.directory_link in ("id", "email"):
                    continue
                m = index.match(inst)
                outcomes[inst.pk] = m
                if m.person is None or (m.how == "name") != by_name:
                    continue
                if (
                    current is not None
                    and current.pk == m.person.pk
                    and (inst.directory_link == m.how or m.how != "id")
                ):
                    # Same person. Only a match by ID is stronger than what is saved: an email match
                    # may rest on the email copied from this very row after a name match.
                    continue
                inst.directory_person, inst.directory_link = m.person, m.how
                inst.save(update_fields=["directory_person", "directory_link"])
                result.linked += 1
                result.changes.append(
                    {"what": "linked", "instructor": inst.name, "person": str(m.person), "how": m.how}
                )
        for inst in instructors:
            m = outcomes.get(inst.pk)
            if m is None or m.person is not None:
                continue
            current = inst.directory_person
            if current is not None and current.active:
                continue  # keep an earlier name match the data no longer singles out
            if inst.directory_person_id is not None:
                inst.directory_person, inst.directory_link = None, ""
                inst.save(update_fields=["directory_person", "directory_link"])
            result.ambiguous += m.ambiguous
            result.unmatched += not m.ambiguous
        result.emails_updated += copy_emails(result)
    return result


def copy_emails(result: Result | None = None, instructors=None) -> int:
    """Give matched instructors the directory's email. Returns how many changed."""
    if not conf.value("INSTRUCTOR_DIRECTORY_UPDATE_EMAILS"):
        return 0
    if instructors is None:
        instructors = Instructor.objects.filter(directory_person__active=True).exclude(directory_person__email="")
    changed = []
    if hasattr(instructors, "select_related"):
        instructors = instructors.select_related("directory_person")
    for inst in instructors:
        person = inst.directory_person
        if person is None or not person.active or not person.email or inst.directory_link == "none":
            continue
        if inst.email.lower() != person.email.lower():
            if result is not None:
                result.changes.append(
                    {"what": "instructor_email", "instructor": inst.name, "old": inst.email, "new": person.email}
                )
            inst.email = person.email
            changed.append(inst)
    Instructor.objects.bulk_update(changed, ["email"])
    return len(changed)


# --- A refresh, start to finish ---------------------------------------------------------------


def refresh(trigger: str = "sync_directory", username: str = "", allow_drop: bool = False, request=None, source=None):
    """Read the directory, save it, match instructors, and record the run. Returns the DirectoryRefresh.

    A source that can't be read still leaves the run recorded as failed, and
    instructors are still matched against the rows saved last time.
    """
    run = DirectoryRefresh.objects.create(trigger=trigger[:20], username=username[:150])
    result = Result()
    error = ""
    try:
        src = source or get_source()
        run.source = src.name[:40]
        rows = src.read()
        save_rows(rows, allow_drop=allow_drop, result=result)
    except DirectoryError as exc:
        error = str(exc)
    except Exception as exc:  # recorded for the page, then raised for the log
        error = f"Stopped by an unexpected error: {type(exc).__name__}: {exc}"
        finish(run, result, error, request)
        raise
    try:
        link_all(result)
    except Exception as exc:
        finish(run, result, error or f"Matching stopped by an unexpected error: {exc}", request)
        raise
    finish(run, result, error, request)
    return run


def finish(run: DirectoryRefresh, result: Result, error: str = "", request=None) -> None:
    run.finished = timezone.now()
    for f in ("rows", "added", "changed", "deactivated", "linked", "emails_updated", "unmatched", "ambiguous"):
        setattr(run, f, getattr(result, f))
    run.error = error
    run.warnings = list(result.warnings)
    run.changes = result.changes[: DirectoryRefresh.KEEP_CHANGES]
    if error:
        run.status = DirectoryRefresh.FAILED
    elif result.warnings:
        run.status = DirectoryRefresh.WARNING
    else:
        run.status = DirectoryRefresh.OK
    run.save()
    audit.record(
        "directory.refreshed",
        request,
        include_ip=request is not None,
        id=run.pk,
        status=run.status,
        source=run.source,
        rows=run.rows,
        added=run.added,
        changed=run.changed,
        left=run.deactivated,
        held_back=result.held_back,
        matched=run.linked,
        emails_updated=run.emails_updated,
        unmatched=run.unmatched,
        ambiguous=run.ambiguous,
        error=error[:300],
    )
    old = DirectoryRefresh.objects.values_list("pk", flat=True)[DirectoryRefresh.KEEP :]
    DirectoryRefresh.objects.filter(pk__in=list(old)).delete()


# --- Administrator decisions --------------------------------------------------------------------


def link_by_hand(instructor: Instructor, person: DirectoryPerson, request=None) -> None:
    old = instructor.directory_person
    instructor.directory_person, instructor.directory_link = person, "manual"
    instructor.save(update_fields=["directory_person", "directory_link"])
    audit.record(
        "directory.matched_by_hand",
        request,
        obj=instructor,
        directory_id=person.institution_id,
        previous=old.institution_id if old else "-",
    )
    copy_emails(instructors=[instructor])


def mark_not_in_directory(instructor: Instructor, request=None) -> None:
    old = instructor.directory_person
    instructor.directory_person, instructor.directory_link = None, "none"
    instructor.save(update_fields=["directory_person", "directory_link"])
    audit.record("directory.marked_not_listed", request, obj=instructor, previous=old.institution_id if old else "-")


def allow_automatic(instructor: Instructor, request=None) -> None:
    """Undo an administrator's decision: the next refresh matches this instructor again."""
    instructor.directory_person, instructor.directory_link = None, ""
    instructor.save(update_fields=["directory_person", "directory_link"])
    audit.record("directory.match_reset", request, obj=instructor)
    link_all()


# --- What the admin pages show ------------------------------------------------------------------


def teaching_now() -> Q:
    """Instructors of a listed section in a term that has not ended."""
    return Q(sections__listed=True) & Q(sections__term__in=Term.objects.filter(Term.not_ended_q()).values("pk"))


def review() -> dict:
    """Instructors teaching now who have no directory row, and the name matches to check."""
    index = Index()
    waiting = []
    current = Instructor.objects.filter(teaching_now()).distinct().order_by("name")
    for inst in current.filter(directory_person__isnull=True).exclude(directory_link="none"):
        waiting.append({"instructor": inst, "match": index.match(inst)})
    by_name = list(current.filter(directory_link="name").select_related("directory_person"))
    return {
        "waiting": waiting,
        "by_name": by_name,
        "not_listed": list(current.filter(directory_link="none")),
    }


def status() -> dict:
    """For the status box on the Schedule sync and Instructor directory pages."""
    on = configured()
    description, problem = "", ""
    if on:
        try:
            description = get_source().describe()
        except DirectoryError as exc:
            problem = str(exc)
    last = DirectoryRefresh.objects.first()
    teaching = Instructor.objects.filter(teaching_now()).distinct()
    return {
        "on": on,
        "description": description,
        "problem": problem,
        "last": last,
        "last_ok": DirectoryRefresh.objects.exclude(
            status__in=[DirectoryRefresh.FAILED, DirectoryRefresh.RUNNING]
        ).first(),
        "people": DirectoryPerson.objects.filter(active=True).count(),
        "teaching": teaching.count(),
        "teaching_matched": teaching.filter(directory_person__active=True).count(),
        "to_review": teaching.filter(directory_person__isnull=True).exclude(directory_link="none").count(),
    }


# --- Single sign-on ---------------------------------------------------------------------------------


def person_for_sign_in(sso_value: str = "", employee_id: str = "", email: str = "") -> DirectoryPerson | None:
    """The active directory row for someone signing in: by sign-in ID, then instructor ID, then email.

    A value that matches more than one row matches none of them.
    """
    people = DirectoryPerson.objects.filter(active=True)
    for lookup, value in (("sso_id__iexact", sso_value), ("institution_id", employee_id), ("email__iexact", email)):
        if not value:
            continue
        found = list(people.filter(**{lookup: value})[:2])
        if len(found) == 1:
            return found[0]
    return None


def instructor_for_sign_in(sso_value: str = "", employee_id: str = "", email: str = "") -> Instructor | None:
    """The schedule instructor matched to that directory row (the one with a login first)."""
    if not DirectoryPerson.objects.exists():
        return None
    person = person_for_sign_in(sso_value, employee_id, email)
    if person is None:
        return None
    instructors = list(person.instructors.exclude(directory_link="none").order_by("user_id", "pk"))
    with_login = [i for i in instructors if i.user_id]
    return (with_login or instructors or [None])[0]
