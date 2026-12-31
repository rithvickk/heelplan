"""Shared pytest fixtures.

Fixtures build small, hand-made catalogs in code, so tests don't break when
someone edits data/courses.json, and every test's inputs are visible right here.
"""

from __future__ import annotations

from datetime import UTC, datetime, time

import pytest

from heelplan.catalog.catalog import Catalog
from heelplan.catalog.models import Course, MeetingTime, Section, Weekday
from heelplan.common import Grade, Season, Term
from heelplan.prerequisites.expressions import AllOf, AnyOf, CourseReq
from heelplan.requirements.models import (
    CourseMatcher,
    Program,
    ProgramKind,
    Requirement,
    RequirementKind,
)

SPRING_2027 = Term(Season.SPRING, 2027)


def make_course(
    course_id: str,
    credits: int = 3,
    *,
    prereq=None,
    gen_eds=(),
    offered=None,
    coreqs=(),
    title: str | None = None,
    concurrent=None,
) -> Course:
    subject, number = course_id.split()
    kwargs = {}
    if offered is not None:
        kwargs["offered"] = frozenset(offered)
    return Course(
        subject,
        number,
        title or f"Course {course_id}",
        credits,
        gen_eds=frozenset(gen_eds),
        prerequisites=prereq,
        corequisites=frozenset(coreqs),
        concurrent=concurrent,
        **kwargs,
    )


def make_section(
    course_id: str, number: str, days: str, start: str, end: str, term: Term = SPRING_2027
) -> Section:
    meeting = MeetingTime(
        Weekday.parse_days(days), time.fromisoformat(start), time.fromisoformat(end)
    )
    return Section(course_id, number, term, "Staff", (meeting,))


def at(hour: int, day: int = 1) -> datetime:
    return datetime(2027, 1, day, hour, tzinfo=UTC)


@pytest.fixture
def courses() -> list[Course]:
    c_min = Grade.C
    return [
        make_course("COMP 110", gen_eds=["FC-QUANT"], title="Intro to Programming"),
        make_course("COMP 210", prereq=CourseReq("COMP 110", c_min), title="Data Structures"),
        make_course("COMP 211", prereq=CourseReq("COMP 210", c_min)),
        make_course(
            "COMP 301", prereq=AllOf((CourseReq("COMP 210", c_min), CourseReq("COMP 211", c_min)))
        ),
        make_course("COMP 283", prereq=CourseReq("MATH 231")),
        make_course(
            "COMP 455",
            prereq=AllOf(
                (CourseReq("COMP 210"), AnyOf((CourseReq("COMP 283"), CourseReq("MATH 381"))))
            ),
        ),
        make_course("COMP 421", prereq=CourseReq("COMP 301")),
        make_course("COMP 426", prereq=CourseReq("COMP 301"), offered=[Season.FALL]),
        make_course("MATH 231", 4, gen_eds=["FC-QUANT"]),
        make_course("MATH 232", 4, prereq=CourseReq("MATH 231")),
        make_course("MATH 381", prereq=CourseReq("MATH 232")),
        make_course(
            "PHYS 118", 4, gen_eds=["FC-NATSCI"], prereq=CourseReq("MATH 231"), coreqs=["PHYS 118L"]
        ),
        make_course("PHYS 118L", 1, gen_eds=["FC-LAB"], coreqs=["PHYS 118"]),
        make_course("ENGL 105", 3),
    ]


@pytest.fixture
def sections() -> list[Section]:
    return [
        make_section("COMP 210", "001", "MWF", "10:10", "11:00"),
        make_section("COMP 210", "002", "TR", "14:00", "15:15"),
        make_section("COMP 211", "001", "TR", "14:30", "15:45"),
        make_section("MATH 232", "001", "MWF", "11:00", "11:50"),
    ]


@pytest.fixture
def catalog(courses: list[Course], sections: list[Section]) -> Catalog:
    return Catalog(courses, sections)


@pytest.fixture
def mini_major() -> Program:
    return Program(
        id="MINI",
        name="Mini CS",
        kind=ProgramKind.MAJOR,
        catalog_year="2025-2026",
        requirements=(
            Requirement(
                "core",
                "Core",
                RequirementKind.ALL,
                CourseMatcher(courses=frozenset({"COMP 110", "COMP 210", "COMP 211"})),
            ),
            Requirement(
                "discrete",
                "Discrete",
                RequirementKind.CHOOSE,
                CourseMatcher(courses=frozenset({"COMP 283", "MATH 381"})),
                count=1,
            ),
            Requirement(
                "electives",
                "Upper electives",
                RequirementKind.CHOOSE,
                CourseMatcher(subject="COMP", min_level=400),
                count=2,
            ),
        ),
    )


@pytest.fixture
def mini_gen_ed() -> Program:
    return Program(
        id="GE",
        name="Gen Ed",
        kind=ProgramKind.GEN_ED,
        catalog_year="2025-2026",
        requirements=(
            Requirement(
                "writing",
                "Writing",
                RequirementKind.ALL,
                CourseMatcher(courses=frozenset({"ENGL 105"})),
            ),
            Requirement(
                "quant",
                "Quant",
                RequirementKind.CHOOSE,
                CourseMatcher(attribute="FC-QUANT"),
                count=1,
            ),
            Requirement(
                "aesth",
                "Aesthetics",
                RequirementKind.CHOOSE,
                CourseMatcher(attribute="FC-AESTH"),
                count=1,
            ),
        ),
    )
