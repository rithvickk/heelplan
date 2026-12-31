"""Catalog domain models.

A ``Course`` is the catalog entry (COMP 210, 3 credits, prerequisites).
A ``Section`` is one offering of a course in one term (COMP 210-001, Spring 2027,
MWF 10:10-11:00). Keeping them separate mirrors how the registrar thinks about
the data and maps directly onto two database tables in Phase 2.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import time
from enum import Enum

from heelplan.common import Season, Term, normalize_course_id
from heelplan.prerequisites.expressions import PrereqExpr

_DEFAULT_OFFERED = frozenset({Season.FALL, Season.SPRING})


@dataclass(frozen=True)
class Course:
    subject: str
    number: str
    title: str
    credits: float  # UNC has half credits: most business courses are 1.5
    description: str = ""
    gen_eds: frozenset[str] = frozenset()
    prerequisites: PrereqExpr | None = None
    corequisites: frozenset[str] = frozenset()
    # "Pre- or corequisites": finished before this course or taken in the same semester
    concurrent: PrereqExpr | None = None
    offered: frozenset[Season] = _DEFAULT_OFFERED

    def __post_init__(self) -> None:
        # Frozen dataclasses block normal assignment, so normalization uses
        # object.__setattr__. This runs only during construction.
        subject = self.subject.strip().upper()
        number = self.number.strip().upper()
        if not subject.isalpha():
            raise ValueError(f"Course subject must be letters, got {self.subject!r}")
        if not re.match(r"^\d", number):
            raise ValueError(f"Course number must start with a digit, got {self.number!r}")
        if not self.title.strip():
            raise ValueError(f"{subject} {number}: title must not be empty")
        if not 0 <= self.credits <= 12:
            raise ValueError(f"{subject} {number}: credits must be 0-12, got {self.credits}")
        if not self.offered:
            raise ValueError(f"{subject} {number}: must be offered in at least one season")
        object.__setattr__(self, "subject", subject)
        object.__setattr__(self, "number", number)
        object.__setattr__(self, "gen_eds", frozenset(g.strip().upper() for g in self.gen_eds))
        object.__setattr__(
            self, "corequisites", frozenset(normalize_course_id(c) for c in self.corequisites)
        )

    @property
    def course_id(self) -> str:
        return f"{self.subject} {self.number}"

    @property
    def level(self) -> int:
        """Numeric part of the course number: ``"89H"`` -> 89."""
        match = re.match(r"\d+", self.number)
        assert match is not None  # guaranteed by __post_init__
        return int(match.group())

    def is_offered_in(self, season: Season) -> bool:
        return season in self.offered


class Weekday(Enum):
    MON = "M"
    TUE = "T"
    WED = "W"
    THU = "R"  # registrar convention: R = Thursday, so T stays Tuesday
    FRI = "F"

    @classmethod
    def parse_days(cls, raw: str) -> frozenset[Weekday]:
        """``"MWF"`` -> {MON, WED, FRI}; ``"TR"`` -> {TUE, THU}."""
        days = set()
        for char in raw.strip().upper():
            try:
                days.add(cls(char))
            except ValueError:
                raise ValueError(f"Unknown day code {char!r} in {raw!r} (use MTWRF)") from None
        return frozenset(days)


_DAY_ORDER = list(Weekday)


@dataclass(frozen=True)
class MeetingTime:
    days: frozenset[Weekday]
    start: time
    end: time
    location: str = ""

    def __post_init__(self) -> None:
        if not self.days:
            raise ValueError("A meeting must happen on at least one day")
        if self.start >= self.end:
            raise ValueError(f"Meeting start {self.start} must be before end {self.end}")

    def overlaps(self, other: MeetingTime) -> bool:
        """Two meetings conflict if they share a day and their time ranges intersect.

        Intervals are half-open: a class ending at 10:00 does not conflict with one
        starting at 10:00.
        """
        return bool(self.days & other.days) and self.start < other.end and other.start < self.end

    @property
    def day_codes(self) -> str:
        return "".join(d.value for d in _DAY_ORDER if d in self.days)

    def __str__(self) -> str:
        return f"{self.day_codes} {self.start:%H:%M}-{self.end:%H:%M}"


class SectionComponent(Enum):
    LECTURE = "LEC"
    LAB = "LAB"
    RECITATION = "REC"


@dataclass(frozen=True)
class Section:
    course_id: str
    section_number: str
    term: Term
    instructor: str
    meetings: tuple[MeetingTime, ...] = field(default_factory=tuple)
    component: SectionComponent = SectionComponent.LECTURE
    # From UNC's public Class Search: open seats when it was imported (``seats_as_of``,
    # an ISO date) and how it's taught ("In-Person (On Campus)", "Remote Only").
    available_seats: int | None = None
    seats_as_of: str = ""
    mode: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "course_id", normalize_course_id(self.course_id))
        if not self.section_number.strip():
            raise ValueError("section_number must not be empty")

    @property
    def section_id(self) -> str:
        """Stable, URL-safe identifier, e.g. ``2027SP-COMP210-001``."""
        return f"{self.term.code}-{self.course_id.replace(' ', '')}-{self.section_number}"

    def conflicts_with(self, other: Section) -> bool:
        return any(a.overlaps(b) for a in self.meetings for b in other.meetings)
