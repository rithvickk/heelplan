"""Prerequisites as AND/OR expression trees.

"COMP 210 (C or better) AND (MATH 231 OR MATH 241)" is not a single edge in a graph.
It is a tree:

            AllOf
           /     \\
    CourseReq    AnyOf
    COMP 210    /     \\
    min C   MATH 231  MATH 241

Every function below is a recursive walk over that tree. Python's ``match`` statement
dispatches on the node type, which keeps each case readable.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from heelplan.common import Grade, normalize_course_id


@dataclass(frozen=True)
class CourseReq:
    """Leaf: a specific course, completed with at least ``min_grade``."""

    course_id: str
    min_grade: Grade = Grade.D  # D = lowest passing letter, i.e. "just pass it"

    def __post_init__(self) -> None:
        object.__setattr__(self, "course_id", normalize_course_id(self.course_id))


@dataclass(frozen=True)
class AllOf:
    """Every child must be satisfied (logical AND)."""

    children: tuple[PrereqExpr, ...]

    def __post_init__(self) -> None:
        if not self.children:
            raise ValueError("AllOf needs at least one child")


@dataclass(frozen=True)
class AnyOf:
    """At least one child must be satisfied (logical OR)."""

    children: tuple[PrereqExpr, ...]

    def __post_init__(self) -> None:
        if not self.children:
            raise ValueError("AnyOf needs at least one child")


type PrereqExpr = CourseReq | AllOf | AnyOf

GradeBook = Mapping[str, Grade]
"""Course ID -> best grade earned (or assumed, when planning ahead)."""


def is_satisfied(expr: PrereqExpr, grades: GradeBook) -> bool:
    match expr:
        case CourseReq(course_id=course_id, min_grade=min_grade):
            earned = grades.get(course_id)
            return earned is not None and earned.meets(min_grade)
        case AllOf(children=children):
            return all(is_satisfied(child, grades) for child in children)
        case AnyOf(children=children):
            return any(is_satisfied(child, grades) for child in children)
    raise TypeError(f"Not a prerequisite expression: {expr!r}")


def unmet(expr: PrereqExpr, grades: GradeBook) -> PrereqExpr | None:
    """Return the part of ``expr`` still unsatisfied, or ``None`` if it is satisfied.

    Example: for ``COMP 210 AND (MATH 231 OR MATH 241)`` with COMP 210 done, this
    returns ``MATH 231 OR MATH 241``. That is exactly what a student needs to see.
    """
    match expr:
        case CourseReq():
            return None if is_satisfied(expr, grades) else expr
        case AllOf(children=children):
            remaining = [r for child in children if (r := unmet(child, grades)) is not None]
            if not remaining:
                return None
            return remaining[0] if len(remaining) == 1 else AllOf(tuple(remaining))
        case AnyOf():
            return None if is_satisfied(expr, grades) else expr
    raise TypeError(f"Not a prerequisite expression: {expr!r}")


def referenced_courses(expr: PrereqExpr) -> frozenset[str]:
    """Every course ID mentioned anywhere in the tree."""
    match expr:
        case CourseReq(course_id=course_id):
            return frozenset({course_id})
        case AllOf(children=children) | AnyOf(children=children):
            return frozenset().union(*(referenced_courses(c) for c in children))
    raise TypeError(f"Not a prerequisite expression: {expr!r}")


def certainly_required(expr: PrereqExpr) -> frozenset[str]:
    """Courses needed on *every* way through ``expr``: all of an AND, but only what every
    branch of an OR shares. "MATH 110 and (MATH 130 or 129P)" -> {"MATH 110"}."""
    if isinstance(expr, CourseReq):
        return frozenset({expr.course_id})
    sets = [certainly_required(child) for child in expr.children]
    if isinstance(expr, AllOf):
        return frozenset().union(*sets)
    return frozenset.intersection(*sets) if sets else frozenset()


def courses_to_satisfy(
    expr: PrereqExpr,
    grades: GradeBook,
    cost: Callable[[str], float] | None = None,
) -> frozenset[str]:
    """Choose a cheap set of *additional* courses that would satisfy ``expr``.

    Assumes each newly taken course earns at least its required minimum grade.
    For OR nodes we pick the cheapest branch, where ``cost(course_id)`` defaults
    to 1 per course. The planner passes a smarter cost that counts the course's
    own missing prerequisites too. This is a greedy choice, not a global optimum.
    """
    cost_of = cost or (lambda _course_id: 1)

    def total(courses: frozenset[str]) -> tuple[float, tuple[str, ...]]:
        # Ties break alphabetically so results are deterministic (and testable).
        return sum(cost_of(c) for c in courses), tuple(sorted(courses))

    match expr:
        case CourseReq(course_id=course_id):
            return frozenset() if is_satisfied(expr, grades) else frozenset({course_id})
        case AllOf(children=children):
            return frozenset().union(*(courses_to_satisfy(c, grades, cost) for c in children))
        case AnyOf(children=children):
            if is_satisfied(expr, grades):
                return frozenset()
            options = [courses_to_satisfy(c, grades, cost) for c in children]
            return min(options, key=total)
    raise TypeError(f"Not a prerequisite expression: {expr!r}")


def describe(expr: PrereqExpr) -> str:
    """Human-readable form: ``COMP 210 (C or better) and (MATH 231 or MATH 241)``."""

    def render(node: PrereqExpr, parent: type | None) -> str:
        match node:
            case CourseReq(course_id=course_id, min_grade=min_grade):
                if min_grade is Grade.D:
                    return course_id
                return f"{course_id} ({min_grade.value} or better)"
            case AllOf(children=children):
                text = " and ".join(render(c, AllOf) for c in children)
                return f"({text})" if parent is AnyOf else text
            case AnyOf(children=children):
                text = " or ".join(render(c, AnyOf) for c in children)
                return f"({text})" if parent is AllOf else text
        raise TypeError(f"Not a prerequisite expression: {node!r}")

    return render(expr, None)


# --------------------------------------------------------------------------- serialization
#
# JSON format (used in data/courses.json and the API):
#   "COMP 110"                                  shorthand leaf, any passing grade
#   {"course": "COMP 110", "min_grade": "C"}    leaf with minimum grade
#   {"all": [...]}                              AND
#   {"any": [...]}                              OR


def parse_prereq(data: Any) -> PrereqExpr | None:
    if data is None:
        return None
    if isinstance(data, str):
        return CourseReq(data)
    if isinstance(data, dict):
        if "course" in data:
            min_grade = Grade.parse(data["min_grade"]) if "min_grade" in data else Grade.D
            return CourseReq(data["course"], min_grade)
        if "all" in data:
            return AllOf(tuple(_parse_child(c) for c in data["all"]))
        if "any" in data:
            return AnyOf(tuple(_parse_child(c) for c in data["any"]))
    raise ValueError(f"Cannot parse prerequisite expression: {data!r}")


def _parse_child(data: Any) -> PrereqExpr:
    expr = parse_prereq(data)
    if expr is None:
        raise ValueError("Prerequisite groups cannot contain null")
    return expr


def to_data(expr: PrereqExpr) -> dict[str, Any]:
    """Inverse of :func:`parse_prereq` (always the long form)."""
    match expr:
        case CourseReq(course_id=course_id, min_grade=min_grade):
            return {"course": course_id, "min_grade": min_grade.value}
        case AllOf(children=children):
            return {"all": [to_data(c) for c in children]}
        case AnyOf(children=children):
            return {"any": [to_data(c) for c in children]}
    raise TypeError(f"Not a prerequisite expression: {expr!r}")
