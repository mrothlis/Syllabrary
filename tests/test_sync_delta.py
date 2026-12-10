from datetime import timedelta

import pytest
from django.utils import timezone

from integrations.sis.base import InstructorRecord, SectionRecord, SISAdapter, TermRecord
from syllabrary.models import Course, Section
from syllabrary.sync import sync


def rec(crn, times="MWF 9:00 AM-9:50 AM", who="A1", subject="ENGL", number="1101"):
    return SectionRecord(
        term_code="T1",
        crn=crn,
        subject=subject,
        course_number=number,
        section_number="01",
        title="Course",
        meeting_times=times,
        instructors=(InstructorRecord(external_id=who, name=who),),
    )


class FakeAdapter(SISAdapter):
    """Returns whatever sections the test sets, and fetches 'descriptions' like Banner does."""

    name = "fake"

    def __init__(self, sections):
        super().__init__()
        self.sections, self.asked = sections, []

    def list_terms(self):
        return [TermRecord(code="T1", name="Term")]

    def list_sections(self, term_code):
        out = []
        for s in self.sections:
            if self.wants_description(s.subject, s.course_number):
                self.asked.append((s.subject, s.course_number))
                s = SectionRecord(**{**s.__dict__, "description": f"About {s.subject} {s.course_number}"})
            out.append(s)
        return out


@pytest.mark.django_db
def test_second_sync_reports_only_what_changed():
    a = FakeAdapter([rec("1"), rec("2"), rec("3")])
    first = sync(a)
    assert (first.new, first.changed, first.dropped) == (3, 0, 0)

    a.sections = [rec("1"), rec("2", times="TR 1:00 PM-2:15 PM"), rec("4", who="A2")]
    second = sync(a)
    assert (second.new, second.changed, second.dropped) == (1, 1, 1)
    assert Section.objects.get(crn="2").sis_changed is not None
    assert Section.objects.get(crn="1").sis_changed is None
    assert Section.objects.get(crn="3").listed is False

    a.sections = [rec("1", who="A9"), rec("2", times="TR 1:00 PM-2:15 PM"), rec("3"), rec("4", who="A2")]
    third = sync(a)
    assert (third.new, third.changed, third.dropped) == (0, 1, 0)  # instructor swap on 1
    assert Section.objects.get(crn="3").listed is True


@pytest.mark.django_db
def test_descriptions_fetched_once_then_refreshed_a_few_at_a_time(settings):
    settings.SIS_DESCRIPTION_REFRESH_DAYS = 30
    settings.SIS_DESCRIPTION_REFRESH_PER_RUN = 1
    a = FakeAdapter([rec("1"), rec("2"), rec("3", number="1102"), rec("4", number="1103")])
    assert sync(a).descriptions == 3  # one per course, not per section
    assert Course.objects.get(number="1101").description == "About ENGL 1101"

    a.asked = []
    assert sync(a).descriptions == 0 and a.asked == []  # all fresh

    Course.objects.update(description_checked=timezone.now() - timedelta(days=40))
    a.sections.append(rec("5", subject="HIST", number="2111"))
    a.asked = []
    result = sync(a)
    assert ("HIST", "2111") in a.asked  # new course always fetched
    assert len(set(a.asked)) == 2  # plus one stale course, per the budget
    assert result.descriptions == 2
