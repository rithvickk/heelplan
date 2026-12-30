"""Check a plan the *student* built (e.g. after dragging courses around).

Generation answers "what should I take?"; validation answers "is what I picked
legal?". The frontend planner calls this after every change.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from heelplan.catalog.catalog import Catalog
from heelplan.common import Grade, Term, normalize_course_id
from heelplan.planning.models import PlanIssue
from heelplan.prerequisites.expressions import describe, unmet

_ASSUMED_GRADE = Grade.A


def validate_plan(
    semesters: Iterable[tuple[Term, Sequence[str]]],
    completed: Mapping[str, Grade],
    catalog: Catalog,
    max_credits_per_semester: int = 18,
) -> list[PlanIssue]:
    issues: list[PlanIssue] = []
    grades = dict(completed)
    seen_terms: set[Term] = set()

    for term, raw_ids in sorted(semesters, key=lambda pair: pair[0]):
        if term in seen_terms:
            issues.append(PlanIssue("error", f"{term} appears more than once", term))
        seen_terms.add(term)

        course_ids = [normalize_course_id(c) for c in raw_ids]
        this_term = set(course_ids)
        credits: float = 0
        for course_id in course_ids:
            course = catalog.get(course_id)
            if course is None:
                issues.append(
                    PlanIssue("error", f"{course_id} is not in the catalog", term, course_id)
                )
                continue
            credits += course.credits
            if course_ids.count(course_id) > 1:
                issues.append(
                    PlanIssue("error", f"{course_id} is listed twice in {term}", term, course_id)
                )
            earned = grades.get(course_id)
            if earned is not None and earned.is_passing:
                issues.append(
                    PlanIssue("warning", f"{course_id} was already completed", term, course_id)
                )
            if not course.is_offered_in(term.season):
                issues.append(
                    PlanIssue(
                        "warning",
                        f"{course_id} is not usually offered in {term.season.value}",
                        term,
                        course_id,
                    )
                )
            if course.prerequisites is not None:
                missing = unmet(course.prerequisites, grades)
                if missing is not None:
                    issues.append(
                        PlanIssue(
                            "error",
                            f"{course_id} needs {describe(missing)} completed before {term}",
                            term,
                            course_id,
                        )
                    )
            if course.concurrent is not None:
                alongside = {**grades, **dict.fromkeys(this_term, _ASSUMED_GRADE)}
                missing = unmet(course.concurrent, alongside)
                if missing is not None:
                    issues.append(
                        PlanIssue(
                            "error",
                            f"{course_id} needs {describe(missing)} before or in {term}",
                            term,
                            course_id,
                        )
                    )
            for coreq in sorted(course.corequisites):
                if coreq not in this_term and coreq not in grades:
                    issues.append(
                        PlanIssue(
                            "error",
                            f"{course_id} must be taken with or after {coreq}",
                            term,
                            course_id,
                        )
                    )

        if credits > max_credits_per_semester:
            issues.append(
                PlanIssue(
                    "warning",
                    f"{credits:g} credits in {term} exceeds your limit of "
                    f"{max_credits_per_semester}",
                    term,
                )
            )

        # Planned courses count as completed for later semesters only.
        # A planned retake replaces a low grade, so use the assumed (top) grade.
        for course_id in course_ids:
            grades[course_id] = _ASSUMED_GRADE

    return issues
