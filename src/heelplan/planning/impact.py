""" "What if I delay this course?"

Two questions, two levels of detail:

- :func:`blocked_by` works on the catalog alone: which courses depend on X, and how
  many semesters after X each one can be taken at the earliest.
- :func:`delay_in_plan` works on a concrete plan: move X one term later, then
  cascade, pushing back every dependent course whose prerequisites are no longer
  finished in time. The result says exactly which courses slip, and to when.

Both are pure functions over the catalog and the dependency graph, so they're easy
to test and the API layer only translates JSON.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from heelplan.catalog.catalog import Catalog
from heelplan.common import Grade, Term, normalize_course_id
from heelplan.prerequisites.expressions import is_satisfied
from heelplan.prerequisites.graph import DependencyGraph

_ASSUMED_GRADE = Grade.A  # same assumption as the planner and validator
_MAX_TERMS_TO_SEARCH = 6  # three years: enough to find any fall- or spring-only offering


@dataclass(frozen=True)
class BlockedCourse:
    course_id: str
    semesters_after: int  # minimum number of terms after the delayed course
    direct: bool  # True if the delayed course appears in its own prerequisites


@dataclass(frozen=True)
class Shift:
    course_id: str
    from_term: Term
    to_term: Term


@dataclass(frozen=True)
class DelayResult:
    semesters: tuple[tuple[Term, tuple[str, ...]], ...]  # the new plan, in term order
    shifts: tuple[Shift, ...]  # the delayed course first, then the cascade in term order
    original_last_term: Term
    new_last_term: Term

    @property
    def graduation_delayed(self) -> bool:
        return self.new_last_term > self.original_last_term


def blocked_by(graph: DependencyGraph, course_id: str) -> list[BlockedCourse]:
    """Every course that delaying ``course_id`` could push back, nearest first."""
    course_id = normalize_course_id(course_id)
    direct = graph.successors(course_id)
    distances = graph.longest_distances_from(course_id)
    return sorted(
        (BlockedCourse(c, d, c in direct) for c, d in distances.items()),
        key=lambda b: (b.semesters_after, b.course_id),
    )


def delay_in_plan(
    semesters: Iterable[tuple[Term, Sequence[str]]],
    course_id: str,
    completed: Mapping[str, Grade],
    catalog: Catalog,
    graph: DependencyGraph,
) -> DelayResult:
    """Move ``course_id`` to the next term it's offered and cascade the consequences.

    Only courses that depend on the delayed one (its graph descendants, plus any
    course taken with a moved corequisite) are moved. Problems that already existed
    in the plan are left alone: they're the validator's job, not this function's.

    Raises ``ValueError`` if the course isn't in the plan, and
    :class:`~heelplan.catalog.catalog.UnknownCourseError` if it isn't in the catalog.
    """
    target = normalize_course_id(course_id)
    catalog.require(target)
    term_of: dict[str, Term] = {}
    for term, raw_ids in semesters:
        for raw in raw_ids:
            term_of[normalize_course_id(raw)] = term
    if target not in term_of:
        raise ValueError(f"{target} isn't in this plan, so there's nothing to delay")
    original = dict(term_of)

    # Only courses that were fine before the delay get moved. One that was already
    # missing a prerequisite would otherwise be pushed back forever.
    was_valid = {
        cid
        for cid in term_of
        if (course := catalog.get(cid)) is not None
        and (
            course.prerequisites is None
            or is_satisfied(course.prerequisites, _grades_before(term_of[cid], original, completed))
        )
        and (
            course.concurrent is None
            or is_satisfied(
                course.concurrent, _grades_before(term_of[cid], original, completed, True)
            )
        )
    }

    term_of[target] = _next_offered_term(catalog, target, term_of[target])
    affected = graph.descendants(target)

    # Fixed-point loop: keep pushing courses later until every affected course has
    # its prerequisites done in an earlier term and no moved corequisite lands after
    # it. Courses only ever move later, and each one was satisfiable before, so this
    # terminates.
    changed = True
    while changed:
        changed = False
        for cid in sorted(term_of, key=lambda c: (term_of[c], c)):
            course = catalog.get(cid)
            if cid == target or cid not in was_valid or course is None:
                continue
            term = term_of[cid]
            late_prereq = (
                cid in affected
                and course.prerequisites is not None
                and not is_satisfied(course.prerequisites, _grades_before(term, term_of, completed))
            )
            # Corequisites are "with or after": a moved one drags this course along.
            late_coreq = any(
                term_of[co] > term and term_of[co] != original[co]
                for co in course.corequisites
                if co in term_of
            )
            # "Pre- or corequisites" must still come before or in the same term.
            late_concurrent = course.concurrent is not None and not is_satisfied(
                course.concurrent, _grades_before(term, term_of, completed, True)
            )
            if late_prereq or late_coreq or late_concurrent:
                term_of[cid] = _next_offered_term(catalog, cid, term)
                affected |= graph.descendants(cid)
                changed = True

    shifts = [Shift(c, original[c], term_of[c]) for c in term_of if term_of[c] != original[c]]
    shifts.sort(key=lambda s: (s.course_id != target, s.to_term, s.course_id))

    by_term: dict[Term, list[str]] = {t: [] for t in original.values()}
    for cid, term in term_of.items():
        by_term.setdefault(term, []).append(cid)
    new_plan = tuple((t, tuple(sorted(by_term[t]))) for t in sorted(by_term))
    return DelayResult(
        semesters=new_plan,
        shifts=tuple(shifts),
        original_last_term=max(original.values()),
        new_last_term=max(term_of.values()),
    )


def _grades_before(
    term: Term,
    term_of: Mapping[str, Term],
    completed: Mapping[str, Grade],
    inclusive: bool = False,
) -> dict[str, Grade]:
    """Grades for courses done before ``term`` (or by the end of it, if ``inclusive``)."""
    grades = dict(completed)
    grades.update(
        {c: _ASSUMED_GRADE for c, t in term_of.items() if t < term or (inclusive and t == term)}
    )
    return grades


def _next_offered_term(catalog: Catalog, course_id: str, after: Term) -> Term:
    course = catalog.get(course_id)
    term = after.next_regular()
    if course is None:
        return term
    for _ in range(_MAX_TERMS_TO_SEARCH):
        if course.is_offered_in(term.season):
            return term
        term = term.next_regular()
    return term
