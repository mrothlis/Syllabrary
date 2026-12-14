"""The data map: which field of which outside system ends up in which Syllabrary field.

``mappings()`` lists every association, down to the field, for the systems
this site actually uses: the schedule's CSV columns or Banner's field names,
the instructor directory's column names, the attribute names single sign-on
sends, each LMS connection's course mapping, and what goes out by email. Names
an administrator changed on the Connections page are shown as they are now.

``overview()`` lays the same associations out as a picture (an SVG drawn on
the server, so the page needs no JavaScript): outside systems on the left,
Syllabrary's records in the middle, the mail relay on the right. The tables
on the page are its text version.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from django.conf import settings
from django.urls import reverse

from integrations.sis import columns

from . import connection_settings as conf

# Syllabrary's records and their fields: key -> (name people see, {field: label}).
RECORDS = {
    "term": ("Term", {"code": "code", "name": "name", "start_date": "start date", "end_date": "end date"}),
    "course": (
        "Course",
        {
            "subject": "subject",
            "number": "number",
            "title": "title",
            "description": "description",
            "learning_outcomes": "learning outcomes",
        },
    ),
    "section": (
        "Section",
        {
            "term": "term",
            "crn": "section ID (CRN)",
            "section_number": "section number",
            "title": "title",
            "meeting_times": "meeting times",
            "modality": "modality",
            "credits": "credits",
            "location": "location",
            "campus": "campus",
            "start_date": "start date",
            "end_date": "end date",
            "crosslist_group": "cross-list group",
            "instructors": "instructors",
        },
    ),
    "instructor": ("Instructor", {"external_id": "SIS ID", "name": "name", "email": "email"}),
    "directory_person": (
        "Directory person",
        {
            "institution_id": "instructor ID",
            "email": "email",
            "sso_id": "sign-in ID",
            "first_name": "first name",
            "last_name": "last name",
            "name": "full name",
        },
    ),
    "department": (
        "Department",
        {"name": "name", "subjects": "subjects", "sis_names": "official names", "college": "college"},
    ),
    "course_department": (
        "Single-course department",
        {"subject": "subject", "number": "course number", "department": "department"},
    ),
    "college": ("College", {"name": "name"}),
    "user": (
        "User account",
        {"email": "email", "first_name": "first name", "last_name": "last name", "is_staff": "administrator"},
    ),
    "sign_in_link": ("Single sign-on link", {"uid": "sign-in ID"}),
    "lms_link": ("LMS course link", {"context_id": "LMS course ID", "sections": "sections"}),
    "lms_user": ("LMS user", {"sub": "LMS user ID", "user": "account"}),
    "syllabus": ("Syllabus", {"content": "content"}),
    "health_alert": ("Health alert", {"title": "title", "detail": "detail"}),
}


def target_label(target: str) -> str:
    record, _, name = target.partition(".")
    model, fields = RECORDS[record]
    return f"{model}: {fields.get(name, name)}" if name else model


@dataclass
class Mapping:
    connection: str
    source: str  # the outside field (or, going out, the Syllabrary field)
    targets: list[str]  # "record.field" keys of RECORDS (going out: the outside field, as text)
    how: str = "Copied"  # Copied, Matched, Decides, Sent
    note: str = ""
    setting: str = ""  # the connection setting that changes it, if any
    edit: str = ""  # a page that changes it, when not a connection setting
    outgoing: bool = False

    @property
    def records(self) -> set[str]:
        return {t.partition(".")[0] for t in self.targets} if not self.outgoing else {self.source.partition(".")[0]}

    @property
    def target_labels(self) -> list[tuple[str, str]]:
        if self.outgoing:
            return [(t, "") for t in self.targets]
        return [(target_label(t), t.partition(".")[0]) for t in self.targets]

    @property
    def source_label(self) -> str:
        return target_label(self.source) if self.outgoing else self.source

    @property
    def edit_url(self) -> str:
        if self.edit:
            return self.edit
        if self.setting and self.setting in conf.BY_NAME:
            s = conf.BY_NAME[self.setting]
            return reverse("syllabrary:connection", args=[s.connection]) + f"#setting-{s.name}"
        return ""


@dataclass
class System:
    """One outside system, as a box on the left (or right) of the picture."""

    key: str  # a connection key, or "imports"
    title: str
    subtitle: str
    url: str
    side: str = "left"
    mappings: list[Mapping] = field(default_factory=list)


# --- What each connection maps -------------------------------------------------------------

CSV_TARGETS = {
    "code": ["term.code"],
    "name": ["term.name"],
    "start_date": ["term.start_date"],
    "end_date": ["term.end_date"],
    "term_code": ["section.term"],
    "crn": ["section.crn"],
    "subject": ["course.subject"],
    "course_number": ["course.number"],
    "section_number": ["section.section_number"],
    "title": ["section.title", "course.title"],
    "course_title": ["course.title"],
    "description": ["course.description"],
    "learning_outcomes": ["course.learning_outcomes"],
    "meeting_times": ["section.meeting_times"],
    "modality": ["section.modality"],
    "instructor_ids": ["instructor.external_id", "section.instructors"],
    "instructor_names": ["instructor.name"],
    "instructor_emails": ["instructor.email"],
    "credits": ["section.credits"],
    "location": ["section.location"],
    "campus": ["section.campus"],
    "crosslist_group": ["section.crosslist_group"],
}


def _schedule_csv(views: bool = False) -> list[Mapping]:
    """The schedule columns: terms.csv / sections.csv, or the same columns in IT's two views (SIS_ADAPTER=sql)."""
    out = []
    for filename, cols in columns.FILES.items():
        label = filename.replace(".csv", " view") if views else filename
        for col in cols:
            targets = CSV_TARGETS.get(col.name)
            if col.name in ("start_date", "end_date") and filename == "sections.csv":
                targets = [f"section.{col.name}"]
            if not targets:
                continue
            out.append(
                Mapping(
                    "schedule",
                    f"{label} {col.name}",
                    targets,
                    note="Required." if col.required else "",
                )
            )
    return out


def _schedule_banner() -> list[Mapping]:
    m = [
        ("getTerms code", ["term.code"], "", ""),
        ("getTerms description", ["term.name"], "", ""),
        ("courseReferenceNumber", ["section.crn"], "", ""),
        ("subject", ["course.subject"], "", ""),
        ("courseNumber", ["course.number"], "", ""),
        ("sequenceNumber", ["section.section_number"], "", ""),
        ("courseTitle", ["section.title", "course.title"], "", ""),
        ("meetingTime days, beginTime, endTime", ["section.meeting_times"], "", ""),
        ("meetingTime buildingDescription, room", ["section.location"], "", ""),
        ("meetingTime startDate, endDate", ["section.start_date", "section.end_date"], "", ""),
        (
            "instructionalMethodDescription",
            ["section.modality"],
            "Falls back to scheduleTypeDescription when blank.",
            "",
        ),
        ("creditHourLow, creditHourHigh, creditHours", ["section.credits"], "", ""),
        ("campusDescription", ["section.campus"], "", ""),
        ("faculty displayName", ["instructor.name", "section.instructors"], "Primary instructor first.", ""),
        (
            "faculty emailAddress",
            ["instructor.email", "instructor.external_id"],
            "Banner's public search has no stable person ID, so the email (or else the name) is the SIS ID.",
            "",
        ),
        (
            "getCourseDescription",
            ["course.description"],
            "One extra request per new course.",
            "BANNER_SSB_DESCRIPTIONS",
        ),
        (
            "getSyllabus learning outcomes",
            ["course.learning_outcomes"],
            "From the course's Syllabus tab.",
            "BANNER_SSB_OUTCOMES",
        ),
    ]
    return [Mapping("schedule", s, t, note=n, setting=st) for s, t, n, st in m]


def schedule_mappings() -> list[Mapping]:
    adapter = (settings.SIS_ADAPTER or "csv").strip()
    rows = _schedule_banner() if adapter == "banner_ssb" else _schedule_csv(views=adapter == "sql")
    rows.append(
        Mapping(
            "schedule",
            "Terms to sync",
            ["section.term"],
            "Decides",
            "Which terms each sync updates.",
            setting="SIS_SYNC_TERMS",
        )
    )
    return rows


def directory_mappings() -> list[Mapping]:
    from integrations.directory.base import FIELDS, column_names

    names = column_names()
    notes = {
        "institution_id": ("Matched to Instructor: SIS ID first.", ["directory_person.institution_id"]),
        "email": (
            "Then matched by email. Copied to the instructor when the directory's email is used.",
            ["directory_person.email", "instructor.email"],
        ),
        "sso_id": ("Single sign-on looks people up by this first.", ["directory_person.sso_id"]),
        "first_name": ("Used to match by name, as a last resort.", ["directory_person.first_name"]),
        "last_name": ("", ["directory_person.last_name"]),
        "name": ("", ["directory_person.name"]),
    }
    out = []
    for f, (setting, _default, _required) in FIELDS.items():
        note, targets = notes[f]
        out.append(Mapping("directory", f"column {names[f]}", targets, note=note, setting=setting))
    out.append(
        Mapping(
            "directory",
            "(directory row, matched)",
            ["instructor.external_id"],
            "Matched",
            "By instructor ID, then email, then a unique name. An administrator can match by hand.",
            setting="INSTRUCTOR_DIRECTORY_MATCH_BY_NAME",
            edit=reverse("syllabrary:instructor_directory"),
        )
    )
    return out


def _department_source() -> str:
    from integrations.departments.registry import source_name

    return {
        "sis": "SIS course catalog",
        "csv": "IT's CSV file",
        "json": "IT's JSON feed",
        "sql": "IT's database view",
    }.get(source_name(), "Set by hand")


def department_mappings() -> list[Mapping]:
    from integrations.departments.base import field_map
    from integrations.departments.registry import source_name

    edit = reverse("syllabrary:departments")
    from_sis = source_name() == "sis"
    targets = {
        "subject": (["department.subjects", "course_department.subject"], "Only subjects with no department yet."),
        "course_number": (
            ["course_department.number"],
            "Only for a course that belongs to a different department from the rest of its subject.",
        ),
        "department": (
            ["department.name", "department.sis_names"],
            "Matched to a department by its name or official names; a new name makes a new department.",
        ),
        "college": (["college.name", "department.college"], "Only for a department with no college yet."),
    }
    out = []
    for f in field_map():
        names, note = targets[f["field"]]
        source = f"catalog {f['field'].replace('_', ' ')}" if from_sis else f"column {f['column']}"
        setting = "" if from_sis else f"DEPARTMENT_SOURCE_COLUMN_{f['field'].upper()}"
        out.append(Mapping("departments", source, names, note=note, setting=setting, edit="" if setting else edit))
    out.append(
        Mapping(
            "departments",
            "(choices on the Departments page)",
            ["department.subjects", "course_department.department"],
            "Kept",
            "An administrator's choice always wins; the table never undoes it.",
            edit=edit,
        )
    )
    return out


def _names(key: str, attrs: dict) -> str:
    found = attrs.get(key) or []
    shown = ", ".join(found[:2])
    return f"{shown}{', …' if len(found) > 2 else ''}" or "(none)"


def sso_mappings() -> list[Mapping]:
    attrs = conf.sso_attributes()
    uid = "sub" if settings.SSO_PROTOCOL == "oidc" else (_names("uid", attrs) + " or NameID")
    which = conf.value("INSTRUCTOR_DIRECTORY_SSO_VALUE")
    return [
        Mapping(
            "sso",
            uid,
            ["sign_in_link.uid"],
            note="The stable ID that recognizes a returning person. Server-only setting (SSO_ATTR_UID).",
        ),
        Mapping(
            "sso",
            _names("email", attrs),
            ["user.email", "instructor.email"],
            "Matched",
            "Must be at an allowed domain. Finds the instructor with the same email.",
            setting="SSO_ATTR_EMAIL",
        ),
        Mapping("sso", _names("first_name", attrs), ["user.first_name"], setting="SSO_ATTR_FIRST_NAME"),
        Mapping("sso", _names("last_name", attrs), ["user.last_name"], setting="SSO_ATTR_LAST_NAME"),
        Mapping(
            "sso",
            _names("full_name", attrs),
            ["user.first_name", "user.last_name"],
            note="Only when there are no first and last names.",
            setting="SSO_ATTR_FULL_NAME",
        ),
        Mapping(
            "sso",
            _names("employee_id", attrs),
            ["instructor.external_id", "directory_person.institution_id"],
            "Matched",
            "Finds the instructor whose SIS ID is the employee ID.",
            setting="SSO_ATTR_EMPLOYEE_ID",
        ),
        Mapping(
            "sso",
            _names("groups", attrs),
            ["user.is_staff"],
            "Decides",
            "Allowed groups decide who may sign in; administrator groups decide who is an administrator.",
            setting="SSO_ATTR_GROUPS",
        ),
        Mapping(
            "sso",
            dict(conf.SSO_VALUE_CHOICES).get(which, which).split(" (")[0],
            ["directory_person.sso_id"],
            "Matched",
            "Looked up in the instructor directory's sign-in ID column first.",
            setting="INSTRUCTOR_DIRECTORY_SSO_VALUE",
        ),
    ]


def lms_mappings() -> list[Mapping]:
    from integrations.models import LTIPlatform

    out = []
    page = reverse("syllabrary:connection", args=["lms"])
    for p in LTIPlatform.objects.filter(active=True):
        edit = f"{page}#platform-{p.pk}"
        if p.mapping_source:
            note = f"Pattern {p.mapping_pattern}"
            if p.mapping_term_source:
                note += f"; term from {p.mapping_term_source}"
            elif p.mapping_term:
                note += f"; term fixed at {p.mapping_term}"
            out.append(
                Mapping(
                    "lms",
                    f"{p.name}: {p.mapping_source}",
                    ["section.term", "section.crn", "lms_link.sections"],
                    "Matched",
                    note,
                    edit=edit,
                )
            )
        else:
            out.append(
                Mapping(
                    "lms",
                    f"{p.name}: (instructor picks)",
                    ["lms_link.sections"],
                    "Matched",
                    "No course mapping: instructors pick their sections once per course.",
                    edit=edit,
                )
            )
        out.append(Mapping("lms", f"{p.name}: context id", ["lms_link.context_id"], edit=edit))
        out.append(
            Mapping(
                "lms",
                f"{p.name}: sub",
                ["lms_user.sub", "lms_user.user"],
                "Matched",
                "Connected to an account at the first launch"
                + (" by email." if p.trust_email_for_linking else " after one Syllabrary sign-in."),
                edit=reverse("admin:integrations_ltiplatform_change", args=[p.pk]),
            )
        )
    out.append(
        Mapping(
            "lms",
            "Plain link /s/TERM/SECTION/",
            ["section.term", "section.crn"],
            "Matched",
            "Works in any LMS without LTI: each section's address.",
            edit=reverse("lti:setup"),
        )
    )
    return out


def email_mappings() -> list[Mapping]:
    recipients = conf.value("ALERT_EMAILS")
    to = ", ".join(recipients) if recipients else "every superuser with an email address"
    return [
        Mapping(
            "email", "health_alert.title", ["Email subject"], "Sent", outgoing=True, setting="HEALTH_ALERTS_ENABLED"
        ),
        Mapping(
            "email", "health_alert.detail", ["Email body"], "Sent", f"To {to}.", outgoing=True, setting="ALERT_EMAILS"
        ),
    ]


def import_mappings() -> list[Mapping]:
    doc = f"{settings.DOCS_URL}importing/"
    return [
        Mapping(
            "imports", "import_instructor_emails: email", ["instructor.email"], note="CSV run on the server.", edit=doc
        ),
        Mapping(
            "imports",
            "import_learning_outcomes: learning_outcomes",
            ["course.learning_outcomes"],
            note="CSV run on the server.",
            edit=doc,
        ),
        Mapping("imports", "import_syllabi: Word or PDF", ["syllabus.content"], note="Run on the server.", edit=doc),
    ]


def systems() -> list[System]:
    from . import connections

    sched = connections.schedule()
    page = lambda key: reverse("syllabrary:connection", args=[key])  # noqa: E731
    out = [
        System("schedule", "Student information system", sched.system, page("schedule"), mappings=schedule_mappings()),
        System(
            "directory",
            "Instructor directory",
            "The IT department's table",
            page("directory"),
            mappings=directory_mappings(),
        ),
        System(
            "departments",
            "Department table",
            _department_source(),
            page("departments"),
            mappings=department_mappings(),
        ),
        System(
            "sso",
            "Single sign-on",
            settings.SSO_PROTOCOL.upper() if settings.SSO_ENABLED else "Not turned on",
            page("sso"),
            mappings=sso_mappings(),
        ),
        System("lms", "LMS", "LTI 1.3 and plain links", page("lms"), mappings=lms_mappings()),
        System(
            "imports",
            "One-off imports",
            "Commands run on the server",
            f"{settings.DOCS_URL}importing/",
            mappings=import_mappings(),
        ),
        System("email", "Mail relay", "Health alerts go out", page("email"), side="right", mappings=email_mappings()),
    ]
    return out


def mappings() -> list[Mapping]:
    return [m for s in systems() for m in s.mappings]


# --- The picture -------------------------------------------------------------------------

# Line colors, one per system. Each has at least 3:1 contrast with white (WCAG 1.4.11);
# the picture never relies on color alone: every line has a text title and the tables say it all.
COLORS = {
    "schedule": "#1d5fa8",
    "directory": "#7a3db8",
    "departments": "#8a5a00",
    "sso": "#0f7a5a",
    "lms": "#b3261e",
    "imports": "#5b6270",
    "email": "#a0367a",
}

WIDTH = 1000
LEFT_X, LEFT_W = 8, 250
MID_X, MID_W = 400, 230
RIGHT_X, RIGHT_W = 772, 220
SYS_H, SYS_GAP = 62, 18
REC_H, REC_GAP = 36, 10


@dataclass
class Box:
    key: str
    x: int
    y: int
    w: int
    h: int
    title: str
    subtitle: str
    url: str
    label: str  # starts with the visible text, for speech input users  # for screen readers
    dim: bool = False
    current: bool = False
    color: str = ""

    @property
    def cy(self) -> int:
        return self.y + self.h // 2

    @property
    def text_x(self) -> int:
        return self.x + 14

    @property
    def title_y(self) -> int:
        return self.y + (24 if self.subtitle else self.h // 2 + 5)

    @property
    def subtitle_y(self) -> int:
        return self.y + 44


@dataclass
class Edge:
    path: str
    color: str
    title: str
    connection: str
    dim: bool = False


def short(text: str, most: int = 32) -> str:
    """The subtitle as the picture shows it (the same words go in the link's name)."""
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def overview(focus_connection: str = "", focus_record: str = "") -> dict:
    """Boxes and lines for the picture. ``focus_*`` dims everything not related to it."""
    syss = systems()
    used_records: list[str] = []
    for s in syss:
        for m in s.mappings:
            for r in sorted(m.records):
                if r not in used_records:
                    used_records.append(r)
    order = list(RECORDS)
    used_records.sort(key=order.index)

    left = [s for s in syss if s.side == "left"]
    right = [s for s in syss if s.side == "right"]
    left_h = len(left) * SYS_H + (len(left) - 1) * SYS_GAP
    mid_h = len(used_records) * REC_H + (len(used_records) - 1) * REC_GAP
    height = max(left_h, mid_h) + 16
    top_left = (height - left_h) // 2
    top_mid = (height - mid_h) // 2

    def related(s: System) -> bool:
        if focus_connection:
            return s.key == focus_connection
        if focus_record:
            return any(focus_record in m.records for m in s.mappings)
        return True

    boxes_sys: dict[str, Box] = {}
    for i, s in enumerate(left):
        y = top_left + i * (SYS_H + SYS_GAP)
        boxes_sys[s.key] = Box(
            s.key,
            LEFT_X,
            y,
            LEFT_W,
            SYS_H,
            s.title,
            short(s.subtitle),
            s.url,
            f"{s.title}, {short(s.subtitle)}: open",
            dim=not related(s),
            current=s.key == focus_connection,
        )
    for i, s in enumerate(right):
        y = (height - SYS_H) // 2 + i * (SYS_H + SYS_GAP)
        boxes_sys[s.key] = Box(
            s.key,
            RIGHT_X,
            y,
            RIGHT_W,
            SYS_H,
            s.title,
            short(s.subtitle),
            s.url,
            f"{s.title}, {short(s.subtitle)}: open",
            dim=not related(s),
            current=s.key == focus_connection,
        )

    for key, box in boxes_sys.items():
        box.color = COLORS[key]

    records_feeding = {r: set() for r in used_records}
    for s in syss:
        for m in s.mappings:
            for r in m.records:
                records_feeding[r].add(s.key)
    boxes_rec: dict[str, Box] = {}
    for i, r in enumerate(used_records):
        y = top_mid + i * (REC_H + REC_GAP)
        dim = False
        if focus_record:
            dim = r != focus_record
        elif focus_connection:
            dim = focus_connection not in records_feeding[r]
        boxes_rec[r] = Box(
            r,
            MID_X,
            y,
            MID_W,
            REC_H,
            RECORDS[r][0],
            "",
            f"?record={r}#fields",
            f"{RECORDS[r][0]}: show the fields that feed it",
            dim=dim,
            current=r == focus_record,
        )

    pairs: list[tuple[System, str]] = []
    for s in syss:
        recs: list[str] = []
        for m in s.mappings:
            for r in sorted(m.records):
                if r not in recs:
                    recs.append(r)
        pairs += [(s, r) for r in recs]
    # Spread the ends of the lines along each box, so arrowheads don't sit on top of each other.
    leaving = {s.key: [r for t_, r in pairs if t_.key == s.key] for s in syss}
    arriving: dict[str, list[str]] = {}
    for s, r in pairs:
        arriving.setdefault(r, []).append(s.key)

    def offset(index: int, count: int, height: int) -> float:
        return (index - (count - 1) / 2) * min(8, (height - 12) / max(count, 1))

    edges: list[Edge] = []
    for s, r in pairs:
        src, dst = boxes_sys[s.key], boxes_rec[r]
        src_y = src.cy + offset(leaving[s.key].index(r), len(leaving[s.key]), src.h)
        dst_y = dst.cy + offset(arriving[r].index(s.key), len(arriving[r]), dst.h)
        if s.side == "left":
            x1, y1, x2, y2 = src.x + src.w, src_y, dst.x, dst_y
            title = f"{s.title} to {RECORDS[r][0]}"
        else:
            x1, y1, x2, y2 = dst.x + dst.w, dst_y, src.x, src_y
            title = f"{RECORDS[r][0]} to {s.title}"
        bend = (x2 - x1) * 0.45
        path = f"M{x1:.0f},{y1:.1f} C{x1 + bend:.0f},{y1:.1f} {x2 - bend:.0f},{y2:.1f} {x2 - 6:.0f},{y2:.1f}"
        dim = False
        if focus_connection:
            dim = s.key != focus_connection
        elif focus_record:
            dim = r != focus_record
        edges.append(Edge(path, COLORS[s.key], title, s.key, dim))
    return {
        "width": WIDTH,
        "height": height,
        "systems": list(boxes_sys.values()),
        "records": list(boxes_rec.values()),
        "edges": edges,
        "colors": COLORS,
    }


def rows_for_csv() -> list[list[str]]:
    out = [["system", "from", "how", "to", "note", "setting"]]
    for s in systems():
        for m in s.mappings:
            out.append(
                [
                    s.title,
                    m.source_label,
                    m.how,
                    "; ".join(label for label, _ in m.target_labels),
                    m.note,
                    m.setting,
                ]
            )
    return out
