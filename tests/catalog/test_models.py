from datetime import time

import pytest

from heelplan.catalog.models import Course, MeetingTime, Weekday
from tests.conftest import make_section


def test_course_normalizes_subject_and_number() -> None:
    course = Course(" comp ", "110h", "Intro", 3, gen_eds=frozenset({"fc-quant"}))
    assert course.course_id == "COMP 110H"
    assert course.level == 110
    assert course.gen_eds == frozenset({"FC-QUANT"})


@pytest.mark.parametrize(
    ("subject", "number", "title", "credits"),
    [
        ("C0MP", "110", "x", 3),
        ("COMP", "H10", "x", 3),
        ("COMP", "110", "  ", 3),
        ("COMP", "110", "x", -1),
        ("COMP", "110", "x", 13),
    ],
)
def test_invalid_courses_are_rejected(subject: str, number: str, title: str, credits: int) -> None:
    with pytest.raises(ValueError):
        Course(subject, number, title, credits)


def test_courses_are_immutable() -> None:
    course = Course("COMP", "110", "Intro", 3)
    with pytest.raises(AttributeError):
        course.credits = 4  # type: ignore[misc]


def test_parse_days_uses_r_for_thursday() -> None:
    assert Weekday.parse_days("TR") == {Weekday.TUE, Weekday.THU}
    with pytest.raises(ValueError):
        Weekday.parse_days("MX")


def _meeting(days: str, start: str, end: str) -> MeetingTime:
    return MeetingTime(Weekday.parse_days(days), time.fromisoformat(start), time.fromisoformat(end))


@pytest.mark.parametrize(
    ("a", "b", "overlap"),
    [
        (("MWF", "10:10", "11:00"), ("MWF", "10:30", "11:20"), True),
        (("MWF", "10:10", "11:00"), ("MWF", "11:00", "11:50"), False),  # back-to-back is fine
        (("MWF", "10:10", "11:00"), ("TR", "10:10", "11:00"), False),  # different days
        (("MW", "09:00", "12:00"), ("W", "10:00", "10:30"), True),  # containment
    ],
)
def test_meeting_overlap(a: tuple[str, str, str], b: tuple[str, str, str], overlap: bool) -> None:
    assert _meeting(*a).overlaps(_meeting(*b)) is overlap
    assert _meeting(*b).overlaps(_meeting(*a)) is overlap  # symmetric


def test_meeting_must_end_after_start() -> None:
    with pytest.raises(ValueError):
        _meeting("M", "11:00", "10:00")


def test_section_id_is_url_safe_and_includes_term() -> None:
    section = make_section("comp 210", "001", "MWF", "10:10", "11:00")
    assert section.section_id == "2027SP-COMP210-001"
