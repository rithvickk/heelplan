"""Inputs and outputs of the degree planner."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from heelplan.common import Grade, Season, Term, normalize_course_id
from heelplan.requirements.evaluator import ProgramProgress

DISCLAIMER = (
    "HeelPlan is a planning aid, not an official degree audit. Requirements here may be "
    "incomplete or out of date. Confirm your plan with your academic advisor and the "
    "official UNC degree audit (Tar Heel Tracker) before registering."
)


@dataclass(frozen=True)
class CompletedCourse:
    course_id: str
    grade: Grade | str = Grade.PASS  # "passed, grade unknown"; strings like "B+" are parsed

    def __post_init__(self) -> None:
        object.__setattr__(self, "course_id", normalize_course_id(self.course_id))
        if isinstance(self.grade, str):
            object.__setattr__(self, "grade", Grade.parse(self.grade))

    @property
    def earned(self) -> Grade:
        """The grade, typed precisely (``__post_init__`` guarantees it's a Grade)."""
        assert isinstance(self.grade, Grade)
        return self.grade


@dataclass(frozen=True)
class StudentProfile:
    """Everything the student tells us.

    ``class_year`` is the year the student will be in during ``next_term``
    (1 = first-year ... 4 = senior; 5+ = beyond four years).
    ``credits_earned`` is the total on their transcript, which can include AP and
    transfer credit that doesn't map to a specific catalog course.
    """

    program_ids: tuple[str, ...]
    class_year: int
    next_term: Term
    completed: tuple[CompletedCourse, ...] = ()
    credits_earned: float | None = None
    max_credits_per_semester: int = 15
    extra_semesters_allowed: int = 2
    # Requirements the student says are already met, as "<program id>:<requirement id>"
    satisfied_requirements: frozenset[str] = frozenset()
    # When the student wants to graduate; None means the usual four-year timeline
    target_graduation: Term | None = None

    def __post_init__(self) -> None:
        if not self.program_ids:
            raise ValueError("Choose at least one program")
        if not 1 <= self.class_year <= 6:
            raise ValueError("class_year must be between 1 and 6")
        if self.next_term.season is Season.SUMMER:
            raise ValueError("Planning starts in a fall or spring term (summer is not planned yet)")
        if not 3 <= self.max_credits_per_semester <= 24:
            raise ValueError("max_credits_per_semester must be between 3 and 24")
        if self.target_graduation is not None:
            if self.target_graduation.season is Season.SUMMER:
                raise ValueError("Pick a fall or spring graduation term")
            if self.target_graduation < self.next_term:
                raise ValueError("The graduation term can't be before the first planned term")
        if self.credits_earned is not None and not 0 <= self.credits_earned <= 300:
            raise ValueError("credits_earned must be between 0 and 300")
        if not 0 <= self.extra_semesters_allowed <= 6:
            raise ValueError("extra_semesters_allowed must be between 0 and 6")


def format_credits(credits: float) -> str:
    """1.5 -> "1.5", 3.0 -> "3": UNC has half-credit courses, but most are whole."""
    return f"{credits:g}"


class ItemKind(Enum):
    COURSE = "course"  # a specific catalog course
    PLACEHOLDER = "placeholder"  # "any FC-AESTH course", "free elective"


@dataclass(frozen=True)
class CourseOption:
    """A real course suggested for a placeholder."""

    course_id: str
    also_counts: tuple[str, ...] = ()  # other open requirements it would satisfy too


@dataclass(frozen=True)
class PlannedItem:
    label: str
    credits: float
    kind: ItemKind
    course_id: str | None = None
    reasons: tuple[str, ...] = ()
    flexible: bool = False  # True = a suggestion the student can swap freely
    # Placeholders only: the requirement it stands for ("<program id>:<requirement id>";
    # None for a free elective) and real courses that would fill it, best first.
    requirement: str | None = None
    options: tuple[CourseOption, ...] = ()


@dataclass
class PlannedSemester:
    term: Term
    items: list[PlannedItem] = field(default_factory=list)

    @property
    def credits(self) -> float:
        return sum(item.credits for item in self.items)


@dataclass(frozen=True)
class Plan:
    semesters: tuple[PlannedSemester, ...]
    progress: tuple[ProgramProgress, ...]
    warnings: tuple[str, ...]
    credits_earned: float
    projected_total_credits: float
    expected_graduation: Term
    projected_graduation: Term | None
    on_track: bool
    disclaimer: str = DISCLAIMER
    # If the plan runs late: the smallest per-semester credit limit that would finish on time
    suggested_max_credits: int | None = None


@dataclass(frozen=True)
class PlanIssue:
    severity: str  # "error" | "warning"
    message: str
    term: Term | None = None
    course_id: str | None = None
