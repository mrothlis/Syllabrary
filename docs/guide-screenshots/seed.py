"""Build a fictional institution for the guide screenshots.

Run through refresh.sh, which points DATABASE_URL at a throwaway SQLite file.
Every name, course, email and policy here is made up. Writes manifest.json
(URLs and logins the capture script needs) next to the database.
"""

import csv
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.management import call_command  # noqa: E402

from integrations.sis.sql_adapter import SQLAdapter  # noqa: E402
from syllabrary.accounts import create_login  # noqa: E402
from syllabrary.models import (  # noqa: E402
    AccessGrant,
    College,
    Course,
    Department,
    FacultyProfile,
    Instructor,
    Section,
    SharedSection,
    SiteSettings,
    Syllabus,
    SyllabusTemplate,
)
from syllabrary.sync import sync  # noqa: E402

PASSWORD = "guide-screenshots-only"
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
# The fictional institution's SIS reporting database: read-only views of the schedule, the instructor
# directory and the department table, as IT staff would provide them. refresh.sh points the
# SIS_DATABASE_URL, INSTRUCTOR_DIRECTORY_DATABASE_URL and DEPARTMENT_SOURCE_DATABASE_URL at it.
CAMPUS_DB = OUT / "campus_sis"


def campus_table(name: str, header: list[str], rows) -> None:
    """(Re)create one table in the fictional institutional database, every column text."""
    import sqlite3

    con = sqlite3.connect(CAMPUS_DB)
    con.execute(f"DROP TABLE IF EXISTS {name}")
    con.execute(f"CREATE TABLE {name} ({', '.join(f'{h} TEXT' for h in header)})")
    con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(header))})", [list(r) for r in rows])
    con.commit()
    con.close()


def campus_table_from_csv(name: str, path: Path) -> None:
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    campus_table(name, rows[0], rows[1:])


TERMS = [
    ("202608", "Fall 2026", "2026-08-17", "2026-12-11"),
    ("202702", "Spring 2027", "2027-01-11", "2027-05-07"),
]

PEOPLE = {
    "alex": ("900000001", "Alex Example"),
    "riley": ("900000002", "Riley Doe"),
    "sam": ("900000003", "Sam Sample"),
    "jordan": ("900000004", "Jordan Demo"),
    "casey": ("900000005", "Casey Placeholder"),
    "taylor": ("900000006", "Taylor Testwell"),
    "avery": ("900000007", "Avery Sampleton"),
    "quinn": ("900000008", "Quinn Mockford"),
    "drew": ("900000009", "Drew Fictional"),
    "morgan": ("900000010", "Morgan Specimen"),
}

COURSES = {
    ("ENGL", "1101"): (
        "English Composition I",
        "A composition course focusing on skills required for effective writing in a variety of contexts.",
    ),
    ("ENGL", "1102"): (
        "English Composition II",
        "A composition course that develops writing skills beyond the levels of proficiency required by ENGL 1101, with emphasis on research and argument.",
    ),
    ("ENGL", "2111"): (
        "World Literature I",
        "A survey of world literature from ancient times through the mid-seventeenth century.",
    ),
    ("MATH", "1111"): ("College Algebra", "Functions, graphs, and equations with applications."),
    ("MATH", "1113"): (
        "Precalculus",
        "Polynomial, rational, exponential, logarithmic and trigonometric functions in preparation for calculus.",
    ),
    ("MATH", "2253"): (
        "Calculus I",
        "Limits, derivatives and integrals of algebraic and transcendental functions, with applications.",
    ),
    ("BIOL", "1107"): (
        "Principles of Biology I",
        "Cell structure and function, genetics, and evolution for science majors.",
    ),
    ("BIOL", "1108"): (
        "Principles of Biology II",
        "Diversity of life, ecology, and the structure and function of plants and animals.",
    ),
    ("HIST", "2111"): (
        "United States History to 1865",
        "A survey of United States history from the colonial era through the Civil War.",
    ),
    ("HIST", "2112"): (
        "United States History since 1865",
        "A survey of United States history from Reconstruction to the present.",
    ),
    ("PSYC", "1101"): (
        "Introduction to Psychology",
        "A broad survey of the major topics in psychology, including research methods, development, learning and behavior.",
    ),
    ("PSYC", "3500"): ("Research Methods in Psychology", "Design, analysis and reporting of psychological research."),
    ("NURS", "3100"): (
        "Foundations of Nursing Practice",
        "Concepts and skills fundamental to professional nursing practice, with a clinical component.",
    ),
}

# term, crn, subject, number, section, times, modality, people, location
SECTIONS = [
    ("202608", "80001", "ENGL", "1101", "01", "MWF 9:00-9:50", "In person", ["alex"], "Sample Hall 101"),
    ("202608", "80002", "ENGL", "1101", "02", "MWF 10:00-10:50", "In person", ["alex"], "Sample Hall 101"),
    ("202608", "80010", "MATH", "1111", "01", "TR 11:00-12:15", "In person", ["sam"], "Example Building 210"),
    ("202608", "80020", "HIST", "2111", "01", "TR 9:30-10:45", "In person", ["casey"], "Placeholder Hall 140"),
    ("202702", "20001", "ENGL", "1101", "01", "MWF 9:00-9:50", "In person", ["alex"], "Sample Hall 101"),
    ("202702", "20002", "ENGL", "1101", "02", "MWF 10:00-10:50", "In person", ["alex"], "Sample Hall 101"),
    ("202702", "20003", "ENGL", "1102", "01", "TR 12:30-13:45", "In person", ["alex"], "Sample Hall 105"),
    ("202702", "20004", "ENGL", "1102", "02", "TR 14:00-15:15", "In person", ["riley"], "Sample Hall 105"),
    ("202702", "20005", "ENGL", "1102", "W1", "", "Online", ["riley"], ""),
    ("202702", "20006", "ENGL", "2111", "01", "MW 13:00-14:15", "In person", ["riley"], "Sample Hall 210"),
    ("202702", "20007", "ENGL", "1101", "03", "TR 8:00-9:15", "Hybrid", ["morgan"], "Sample Hall 103"),
    ("202702", "20010", "MATH", "1111", "01", "TR 11:00-12:15", "In person", ["sam"], "Example Building 210"),
    ("202702", "20011", "MATH", "1111", "W1", "", "Online", ["sam", "jordan"], ""),
    ("202702", "20012", "MATH", "1113", "01", "MWF 11:00-11:50", "In person", ["jordan"], "Example Building 212"),
    ("202702", "20013", "MATH", "2253", "01", "MTWR 10:00-10:50", "In person", ["jordan"], "Example Building 214"),
    ("202702", "20014", "MATH", "2253", "02", "MTWR 13:00-13:50", "In person", ["sam"], "Example Building 214"),
    ("202702", "20020", "BIOL", "1107", "01", "MW 9:30-10:45", "In person", ["taylor"], "Science Center 120"),
    ("202702", "20021", "BIOL", "1107", "L1", "T 14:00-16:45", "In person", ["taylor"], "Science Center 015"),
    ("202702", "20022", "BIOL", "1108", "01", "TR 9:30-10:45", "In person", ["avery"], "Science Center 120"),
    ("202702", "20023", "BIOL", "1108", "L1", "R 14:00-16:45", "In person", ["avery"], "Science Center 015"),
    ("202702", "20030", "HIST", "2111", "01", "TR 9:30-10:45", "In person", ["casey"], "Placeholder Hall 140"),
    ("202702", "20031", "HIST", "2112", "01", "MWF 12:00-12:50", "In person", ["casey"], "Placeholder Hall 140"),
    ("202702", "20032", "HIST", "2112", "W1", "", "Online", ["drew"], ""),
    ("202702", "20040", "PSYC", "1101", "01", "MWF 8:00-8:50", "In person", ["quinn"], "Mockford Hall 201"),
    ("202702", "20041", "PSYC", "1101", "W1", "", "Online", ["quinn"], ""),
    ("202702", "20042", "PSYC", "3500", "01", "TR 15:30-16:45", "In person", ["drew"], "Mockford Hall 305"),
    ("202702", "20050", "NURS", "3100", "01", "M 8:00-11:50", "In person", ["morgan"], "Health Sciences 110"),
]


def write_schedule(folder: Path) -> None:
    terms = {t[0]: t for t in TERMS}
    with open(folder / "terms.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "name", "start_date", "end_date"])
        w.writerows(TERMS)
    with open(folder / "sections.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "term_code",
                "crn",
                "subject",
                "course_number",
                "section_number",
                "title",
                "description",
                "meeting_times",
                "modality",
                "instructor_ids",
                "instructor_names",
                "instructor_emails",
                "credits",
                "location",
                "campus",
                "start_date",
                "end_date",
            ]
        )
        for term, crn, subj, num, sec, times, mode, who, loc in SECTIONS:
            title, desc = COURSES[(subj, num)]
            ids = ";".join(PEOPLE[p][0] for p in who)
            names = ";".join(PEOPLE[p][1] for p in who)
            emails = ";".join(PEOPLE[p][1].lower().replace(" ", ".") + "@example.edu" for p in who)
            credits = "1" if sec.startswith("L") else "3"
            campus = "Online" if mode == "Online" else "Main Campus"
            w.writerow(
                [
                    term,
                    crn,
                    subj,
                    num,
                    sec,
                    title,
                    desc,
                    times,
                    mode,
                    ids,
                    names,
                    emails,
                    credits,
                    loc,
                    campus,
                    terms[term][2],
                    terms[term][3],
                ]
            )


def content_for(subj: str, num: str, title: str) -> dict:
    return {
        "description": f"<p>{COURSES[(subj, num)][1]}</p>"
        "<p>This section meets the general education writing and reasoning goals for the core curriculum.</p>",
        "learning_outcomes": (
            f"Explain the central ideas of {title}\n"
            "Apply course concepts to new problems and examples\n"
            "Communicate findings clearly in writing\n"
            "Evaluate sources and evidence"
        ),
        "required_materials": (
            f"Example Press, {title}: A Fictional Text, 3rd ed., ISBN 978-0-00-000000-0\n"
            "Access to the course site in the learning management system"
        ),
        "grading": "Homework: 20%\nQuizzes: 15%\nProjects: 25%\nMidterm exam: 15%\nFinal exam: 25%",
        "attendance": (
            "<p>Come to every class prepared. Attendance is taken at the start of each meeting.</p>"
            "<h3>How absences affect your grade</h3>"
            "<table><caption>Attendance scale</caption>"
            '<thead><tr><th scope="col">Absences</th><th scope="col">Effect</th></tr></thead>'
            "<tbody><tr><td>0 to 3</td><td>None</td></tr>"
            "<tr><td>4 to 6</td><td>Final grade lowered by 5 points</td></tr>"
            "<tr><td>7 or more</td><td>Talk to your instructor about withdrawing</td></tr></tbody></table>"
        ),
    }


def main() -> None:
    call_command("migrate", verbosity=0)
    call_command("load_starter_template", verbosity=0)
    schedule = OUT / "schedule"
    schedule.mkdir(parents=True, exist_ok=True)
    write_schedule(schedule)
    campus_table_from_csv("syllabrary_terms", schedule / "terms.csv")
    campus_table_from_csv("syllabrary_sections", schedule / "sections.csv")
    sync(SQLAdapter(url=f"sqlite:///{CAMPUS_DB}", terms_query="", sections_query=""))

    site = SiteSettings.load()
    site.institution_name = "Example University"
    site.site_title = "Syllabus Library"
    site.primary_color = "#1d3c6e"
    site.footer_text = "Example University is a fictional institution used to show Syllabrary's features."
    site.faculty_cvs = True
    site.save()

    template = SyllabusTemplate.default()
    User = get_user_model()
    User.objects.create_superuser("admin", "admin@example.edu", PASSWORD, first_name="Pat", last_name="Admin")
    users = {}
    for key, (ext_id, _name) in PEOPLE.items():
        inst = Instructor.objects.get(external_id=ext_id)
        create_login(inst, PASSWORD)
        inst.refresh_from_db()
        users[key] = inst.user

    arts = College.objects.create(name="College of Arts and Sciences")
    nursing = College.objects.create(name="School of Nursing")
    depts = {}
    for name, subjects, college in [
        ("Department of English", "ENGL", arts),
        ("Department of Mathematics", "MATH", arts),
        ("Department of Biology", "BIOL", arts),
        ("Department of History", "HIST", arts),
        ("Department of Psychology", "PSYC", arts),
        ("Department of Nursing", "NURS", nursing),
    ]:
        depts[subjects] = Department.objects.create(name=name, subjects=subjects, college=college)
    depts["ENGL"].chairs.add(users["riley"])

    # The starter template locks the institution policy sections; their wording comes from here.
    SharedSection.objects.create(
        name="Academic integrity",
        section_key="academic_integrity",
        mode=SharedSection.Mode.LOCKED,
        text="<p>Example University expects every student to do their own work. Submitting another person's work "
        "as your own, or using unauthorized help on an exam, violates the Example University Honor Code.</p>",
    )
    SharedSection.objects.create(
        name="Nondiscrimination and harassment",
        section_key="title_ix",
        mode=SharedSection.Mode.LOCKED,
        text="<p>Example University does not discriminate on the basis of sex, race, disability or any other "
        "protected status. To report a concern, contact the Example University Equal Opportunity Office.</p>",
    )
    SharedSection.objects.create(
        name="Accessibility and accommodations",
        section_key="accessibility",
        mode=SharedSection.Mode.LOCKED,
        text="<h3>Accessibility</h3><p>Students who need accommodations should contact the Example University "
        'Accessibility Office early in the term. See <a href="https://www.example.edu/accessibility">'
        "Accessibility services at Example University</a>.</p>",
    )
    SharedSection.objects.create(
        name="Arts and Sciences writing support",
        college=arts,
        section_key="additional_policies",
        mode=SharedSection.Mode.LOCKED,
        text="<h3>Writing support</h3><p>The College of Arts and Sciences Writing Studio offers free, "
        "one-on-one help with any assignment, in person or online.</p>",
    )
    SharedSection.objects.create(
        name="English attendance starter",
        department=depts["ENGL"],
        section_key="attendance",
        mode=SharedSection.Mode.EDITABLE,
        text="<p>The Department of English expects regular attendance. Missing more than six class meetings "
        "may lower your final grade. Adjust this text for your course.</p>",
    )
    SharedSection.objects.create(
        name="Nursing clinical attendance",
        department=depts["NURS"],
        section_key="attendance",
        mode=SharedSection.Mode.LOCKED,
        text="<p>Clinical hours are required by the nursing program. Missed clinical time must be made up "
        "before the end of the term.</p>",
    )

    def make(crns, owner, status="published", content=None, source=None):
        sections = [Section.objects.get(crn=c) for c in crns]
        c = sections[0].course
        s = Syllabus.objects.create(
            course=c,
            term=sections[0].term,
            template=template,
            owner=users[owner],
            content=content if content is not None else content_for(c.subject, c.number, c.title),
            copied_from=source,
        )
        s.sections.set(sections)
        if status == "published":
            s.publish()
        return s

    # Past term: published.
    alex_fall = make(["80001", "80002"], "alex")
    make(["80010"], "sam")
    make(["80020"], "casey")

    # Spring: a mix of published, drafts and not started, for the dashboard.
    for crns, owner in [
        (["20004", "20005"], "riley"),
        (["20006"], "riley"),
        (["20010"], "sam"),
        (["20011"], "sam"),
        (["20012"], "jordan"),
        (["20013"], "jordan"),
        (["20020"], "taylor"),
        (["20021"], "taylor"),
        (["20030"], "casey"),
        (["20031"], "casey"),
        (["20040"], "quinn"),
        (["20041"], "quinn"),
        (["20050"], "morgan"),
    ]:
        make(crns, owner)
    make(["20014"], "sam", status="draft")
    make(["20042"], "drew", status="draft")
    make(["20022"], "avery", status="draft", content={"description": COURSES[("BIOL", "1108")][1]})
    # Alex: ENGL 1102 is a draft in progress (for editor screenshots); ENGL 1101 not started (copy forward).
    draft = make(
        ["20003"],
        "alex",
        status="draft",
        content={
            "description": COURSES[("ENGL", "1102")][1],
            "learning_outcomes": "Write an argument supported by research\nEvaluate and cite sources",
        },
    )
    draft.apply_starting_text()
    draft.save()

    # Versions: MATH 1111 was revised and republished with a note; Alex's
    # ENGL 1101 has edits that aren't published yet.
    algebra = Syllabus.objects.get(sections__crn="20010")
    algebra.current_version()
    algebra.content["grading"] = "Homework: 20%\nQuizzes: 10%\nProjects: 30%\nMidterm exam: 15%\nFinal exam: 25%"
    algebra.content["required_materials"] += "\nA scientific calculator (graphing calculators are not required)"
    algebra.save()
    algebra.publish(
        note="Moved 5% from quizzes to the group project and added the calculator to required materials.",
        by=users["sam"],
    )
    alex_fall.current_version()
    alex_fall.content["attendance"] = alex_fall.content["attendance"].replace(
        "Attendance is taken at the start of each meeting.",
        "Attendance is taken at the start of each meeting. Two late arrivals count as one absence.",
    )
    alex_fall.save()

    profile = FacultyProfile.objects.create(
        instructor=Instructor.objects.get(external_id=PEOPLE["alex"][0]),
        public=True,
        title="Associate Professor of English",
        department="Department of English",
        summary="Alex Example teaches first-year writing and studies how students learn to revise. "
        "This is a fictional profile used to show the CV feature.",
        education="PhD, Rhetoric and Composition, Example State University, 2014\nMA, English, Sample College, 2009",
        positions="Associate Professor of English, Example University, 2020 to present\n"
        "Assistant Professor of English, Example University, 2014 to 2020",
        teaching="First-year composition\nResearch writing\nWriting pedagogy",
        scholarship="Example, A. (2023). Revision as conversation. Journal of Fictional Writing Studies, 12(2), 1-20.",
        service="Chair, General Education Writing Committee, 2022 to present",
        awards="Example University Teaching Award, 2021",
    )
    profile.save()

    # Access for other people: a TA on Alex's draft, and an English department assistant.
    ta = User.objects.create_user(
        "jamie.helper", "jamie.helper@example.edu", PASSWORD, first_name="Jamie", last_name="Helper"
    )
    AccessGrant.objects.create(
        user=ta,
        syllabus=draft,
        level=AccessGrant.Level.EDIT,
        expires=datetime.date(2027, 5, 7),
        note="Teaching assistant, spring term",
        granted_by=users["alex"],
    )
    assistant = User.objects.create_user(
        "lee.office", "lee.office@example.edu", PASSWORD, first_name="Lee", last_name="Office"
    )
    AccessGrant.objects.create(
        user=assistant,
        department=depts["ENGL"],
        level=AccessGrant.Level.EDIT,
        note="Department administrative assistant",
        granted_by=User.objects.get(username="admin"),
    )

    manifest = {
        "password": PASSWORD,
        "users": {
            "admin": "admin",
            "faculty": users["alex"].username,
            "chair": users["riley"].username,
            "ta": ta.username,
            "assistant": assistant.username,
        },
        "published": Syllabus.objects.get(sections__crn="20010").get_absolute_url(),
        "published_engl": alex_fall.get_absolute_url(),
        "published_nurs": Syllabus.objects.get(sections__crn="20050").get_absolute_url(),
        "draft": str(draft.uuid),
        "draft_steps": template.sections.count(),
        "steps": {s.key: i for i, s in enumerate(template.sections.all(), start=1)},
        "alex_fall": str(alex_fall.uuid),
        "instructor": Instructor.objects.get(external_id=PEOPLE["alex"][0]).get_absolute_url(),
        "not_posted": "/s/202702/20007/",
        "template_admin": f"/admin/syllabrary/syllabustemplate/{template.pk}/change/",
        "department_admin": f"/admin/syllabrary/department/{depts['ENGL'].pk}/change/",
        "history_department": depts["HIST"].pk,
        "spring": "202702",
        "versions": algebra.get_absolute_url() + "versions/",
        "version_1": algebra.get_absolute_url() + "versions/1/",
    }
    manifest.update(lti_snapshots(OUT))
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"Seeded. Manifest: {OUT / 'manifest.json'}")


def lti_snapshots(out: Path) -> dict:
    """Run real LTI launches against a simulated LMS and save the pages it returns."""
    from django.core.cache import cache
    from django.test import Client

    from integrations.lms import lti13
    from integrations.models import LTIPlatform
    from tests.test_lti import CLIENT, DEPLOYMENT, INSTRUCTOR, ISS, FakePlatform

    cache.clear()
    record = LTIPlatform.objects.create(
        name="Example LMS",
        issuer=ISS,
        client_id=CLIENT,
        deployment_ids=DEPLOYMENT,
        auth_login_url=ISS + "/oidc/auth",
        key_set_url=ISS + "/jwks",
        mapping_source="context_label",
        mapping_pattern=r"(?P<term>\d{6})_(?P<crn>\d{5})",
    )
    fake = FakePlatform(record)
    lti13._fetch_jwks = lambda url: fake.jwks()
    ctx = {"id": "ctx-20010", "label": "202702_20010", "title": "MATH 1111 College Algebra"}
    pages = {}
    student = fake.launch(Client(), context=ctx, sub="student-1")
    teacher = fake.launch(Client(), context=ctx, roles=[INSTRUCTOR], sub="sam-sub", email="sam.sample@example.edu")
    unlinked = fake.launch(
        Client(),
        roles=[INSTRUCTOR],
        sub="alex-sub",
        email="alex.example@example.edu",
        context={"id": "ctx-x", "label": "ENGL-SPRING", "title": "English Composition I"},
    )
    for name, resp in [("lti_student", student), ("lti_instructor", teacher), ("lti_link", unlinked)]:
        assert resp.status_code == 200, (name, resp.status_code)
        path = out / f"{name}.html"
        path.write_bytes(resp.content)
        pages[name] = str(path)
    return pages


def add_sync_runs() -> None:
    """Two nightly syncs, for the Schedule sync screenshot (taken last, as it changes the menu)."""
    from django.utils import timezone

    from syllabrary.models import ScheduleSyncRun

    today = timezone.localtime().replace(hour=2, minute=15, second=4, microsecond=0)
    spring = list(Section.objects.filter(term__code="202702").select_related("course").order_by("crn"))

    def change(what, s, fields=()):
        label = f"{s.course.subject} {s.course.number}-{s.section_number}"
        return {"what": what, "term": "202702", "crn": s.crn, "section": label, "fields": list(fields)}

    common = {"kind": "sync", "adapter": "sql", "status": "ok", "terms": ["202608", "202702"]}
    ScheduleSyncRun.objects.create(
        started=today - datetime.timedelta(days=1),
        finished=today - datetime.timedelta(days=1) + datetime.timedelta(seconds=41),
        sections=len(spring),
        changed=1,
        changes=[change("changed", spring[0], ["room"])],
        **common,
    )
    ScheduleSyncRun.objects.create(
        started=today,
        finished=today + datetime.timedelta(seconds=38),
        sections=len(spring) + 2,
        new=2,
        changed=3,
        dropped=1,
        changes=[change("new", spring[1]), change("new", spring[2])]
        + [change("changed", spring[3], ["meeting times", "room"]), change("changed", spring[4], ["instructor"])]
        + [change("changed", spring[5], ["modality"]), change("dropped", spring[6])],
        **common,
    )


def add_health() -> None:
    """A recent backup, health check and audit check for the Site check screenshot, and one
    step of the spring term's Start a new term checklist marked done."""
    from syllabrary.audit import verify_chain
    from syllabrary.models import Heartbeat, Term, TermChecklistItem

    Heartbeat.beat(Heartbeat.BACKUP, detail="syllabrary-nightly.tar.gz.enc")
    Heartbeat.beat(Heartbeat.BACKUP_OFFSITE, detail="to backup-share:/syllabrary")
    Heartbeat.beat(Heartbeat.BACKUP_VERIFIED, detail="syllabrary-nightly.tar.gz.enc: 64 tables restored")
    Heartbeat.beat(Heartbeat.HEALTH_CHECK)
    count, problems = verify_chain()
    Heartbeat.beat(Heartbeat.AUDIT_VERIFIED, ok=not problems, detail=f"{count} events, chain intact")
    TermChecklistItem.objects.update_or_create(
        term=Term.objects.get(code="202702"), key="template", defaults={"done_by": "admin"}
    )


def add_directory() -> None:
    """A made-up instructor directory view from IT staff, read once, for the Instructor directory screenshot.

    Everyone matches by ID except Jordan Demo, who has two rows with that name and neither email.
    """
    from syllabrary import directory

    rows = []
    for key, (ext_id, name) in PEOPLE.items():
        if key == "jordan":
            continue
        first, last = name.split(" ", 1)
        email = name.lower().replace(" ", ".") + "@example.edu"
        rows.append([ext_id, email, email, first, last])
    rows.append(["900000104", "jordan.demo2@example.edu", "jordan.demo2@example.edu", "Jordan", "Demo"])
    rows.append(["900000204", "j.demo@example.edu", "j.demo@example.edu", "Jordan", "Demo"])
    campus_table(
        "syllabrary_instructor_directory", ["instructor_id", "email", "sso_id", "first_name", "last_name"], rows
    )
    directory.refresh(trigger="sync_sis")


def add_department_table() -> None:
    """A made-up official department table view, read once with the schedule sync.

    It agrees with the departments seed.py made, and also says PSYC 3500 belongs to Mathematics.
    """
    from syllabrary import departments

    rows = []
    for d in Department.objects.select_related("college").order_by("name"):
        for subject in d.subject_list():
            rows.append([subject, "", d.name, d.college.name if d.college else ""])
    rows.append(["PSYC", "3500", "Department of Mathematics", "College of Arts and Sciences"])
    campus_table("syllabrary_department_map", ["subject", "course_number", "department", "college"], rows)
    departments.refresh(trigger="sync_sis")


def add_department_choices() -> None:
    """For the Departments screenshots: a new subject with no department yet, a course an administrator moved,
    and one where the administrator kept a course where it was, unlike the official table."""
    from syllabrary import departments
    from syllabrary.models import CourseDepartment, Term

    course = Course.objects.create(
        subject="COMM",
        number="1110",
        title="Public Speaking",
        description="Preparing and delivering speeches to inform and persuade.",
    )
    section = Section.objects.create(
        term=Term.objects.get(code="202702"),
        course=course,
        crn="20060",
        section_number="01",
        meeting_times="MW 14:30-15:45",
        modality="In person",
        credits="3",
        location="Sample Hall 120",
        campus="Main Campus",
        listed=True,
    )
    section.instructors.add(Instructor.objects.get(external_id=PEOPLE["morgan"][0]))
    by_name = {d.name: d for d in Department.objects.all()}
    departments.move_course("ENGL", "2111", by_name["Department of History"])
    departments.move_course("PSYC", "3500", by_name["Department of Psychology"])
    CourseDepartment.objects.update(set_by="admin")


if __name__ == "__main__":
    if "--sync-runs" in sys.argv:
        add_sync_runs()
        add_health()
        add_directory()
        add_department_table()
    elif "--departments" in sys.argv:
        add_department_choices()
    else:
        main()
