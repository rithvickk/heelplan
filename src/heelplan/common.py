"""Shared value types used across every module: grades, terms, and course IDs.

These are deliberately tiny, immutable, and framework-free. Anything that more than
one domain module needs (catalog, prerequisites, planning) lives here so the modules
don't import each other in circles.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from functools import total_ordering

# --------------------------------------------------------------------------- course IDs

_COURSE_ID_PATTERN = re.compile(r"^\s*([A-Za-z]{2,5})\s*-?\s*(\d{1,3}[A-Za-z]?)\s*$")


def normalize_course_id(raw: str) -> str:
    """Turn user-typed IDs like ``"comp210"`` or ``"COMP-210"`` into ``"COMP 210"``.

    Course numbers are strings, not ints: UNC uses suffixes such as ``89H`` (honors).
    """
    match = _COURSE_ID_PATTERN.match(raw)
    if match is None:
        raise ValueError(f"Invalid course ID {raw!r}; expected something like 'COMP 210'")
    subject, number = match.groups()
    return f"{subject.upper()} {number.upper()}"


def split_course_id(course_id: str) -> tuple[str, str]:
    subject, number = normalize_course_id(course_id).split(" ")
    return subject, number


# --------------------------------------------------------------------------- grades

_GRADE_POINTS: dict[str, float] = {
    "A": 4.0,
    "A-": 3.7,
    "B+": 3.3,
    "B": 3.0,
    "B-": 2.7,
    "C+": 2.3,
    "C": 2.0,
    "C-": 1.7,
    "D+": 1.3,
    "D": 1.0,
    "F": 0.0,
}

_GRADE_ALIASES = {
    "PASS": "P",
    "PS": "P",
    "TRANSFER": "TR",
    "AP": "TR",
    "IB": "TR",
    "BE": "TR",  # credit by examination (placement), as Tar Heel Tracker shows it
    "IN PROGRESS": "IP",
}


class Grade(Enum):
    A = "A"
    A_MINUS = "A-"
    B_PLUS = "B+"
    B = "B"
    B_MINUS = "B-"
    C_PLUS = "C+"
    C = "C"
    C_MINUS = "C-"
    D_PLUS = "D+"
    D = "D"
    F = "F"
    PASS = "P"  # pass/fail courses
    TRANSFER = "TR"  # AP / IB / transfer credit: no letter grade
    IN_PROGRESS = "IP"  # taking it now; planned as if passed (re-check after grades post)

    @classmethod
    def parse(cls, raw: str) -> Grade:
        text = raw.strip().upper()
        text = _GRADE_ALIASES.get(text, text)
        try:
            return cls(text)
        except ValueError:
            valid = ", ".join(g.value for g in cls)
            raise ValueError(f"Unknown grade {raw!r}; expected one of {valid}") from None

    @property
    def points(self) -> float | None:
        """Grade points, or ``None`` for grades with no letter (P, TR, IP)."""
        return _GRADE_POINTS.get(self.value)

    @property
    def is_passing(self) -> bool:
        return self is not Grade.F

    def meets(self, minimum: Grade) -> bool:
        """Does earning ``self`` satisfy a requirement of "``minimum`` or better"?

        ASSUMPTION (see docs/tech-debt.md): P, TR and IP satisfy any minimum grade.
        Real UNC rules vary by department; verify before relying on this.
        """
        if not self.is_passing:
            return False
        mine, required = self.points, minimum.points
        if mine is None or required is None:
            return True
        return mine >= required

    def rank(self) -> float:
        """Sort key for choosing the best attempt when a course was retaken."""
        if self.points is not None:
            return self.points
        return 2.0  # P / TR / IP rank like a C: passing, but no better than letter grades


# --------------------------------------------------------------------------- terms


class Season(Enum):
    SPRING = "spring"
    SUMMER = "summer"
    FALL = "fall"


_SEASON_ORDER = {Season.SPRING: 0, Season.SUMMER: 1, Season.FALL: 2}
_SEASON_CODES = {Season.SPRING: "SP", Season.SUMMER: "SU", Season.FALL: "FA"}


@total_ordering
@dataclass(frozen=True)
class Term:
    season: Season
    year: int

    def __post_init__(self) -> None:
        if not 1900 <= self.year <= 2200:
            raise ValueError(f"Implausible year {self.year}")

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Term):
            return NotImplemented
        return (self.year, _SEASON_ORDER[self.season]) < (other.year, _SEASON_ORDER[other.season])

    def __str__(self) -> str:
        return f"{self.season.value.title()} {self.year}"

    @property
    def code(self) -> str:
        """Compact, URL-safe form, e.g. ``2027SP``."""
        return f"{self.year}{_SEASON_CODES[self.season]}"

    def next_regular(self) -> Term:
        """The next fall or spring term (summer is skipped)."""
        if self.season is Season.FALL:
            return Term(Season.SPRING, self.year + 1)
        return Term(Season.FALL, self.year)

    @classmethod
    def parse(cls, raw: str) -> Term:
        """Parse ``"Fall 2027"`` or ``"2027FA"``."""
        text = raw.strip()
        for season, code in _SEASON_CODES.items():
            if text.upper().endswith(code) and text[:-2].isdigit():
                return cls(season, int(text[:-2]))
        parts = text.split()
        if len(parts) == 2 and parts[1].isdigit():
            try:
                return cls(Season(parts[0].lower()), int(parts[1]))
            except ValueError:
                pass
        raise ValueError(f"Invalid term {raw!r}; expected e.g. 'Fall 2027' or '2027FA'")
