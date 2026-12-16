"""Evaluate a student's completed courses against a program's requirements.

Policy (an assumption, recorded in docs/tech-debt.md):

- Within one program, a course counts toward at most one requirement. Requirements
  are checked in file order, so list the specific ones (core courses) before the
  broad ones (electives).
- Across programs, a course may count toward several (e.g. MATH 231 for the CS
  major *and* the FC-QUANT gen ed).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from heelplan.catalog.catalog import Catalog
from heelplan.requirements.models import Program, Requirement, RequirementKind


@dataclass(frozen=True)
class RequirementProgress:
    requirement: Requirement
    applied: tuple[str, ...]
    missing_courses: tuple[str, ...]  # only meaningful for ALL requirements
    remaining_count: int  # courses still needed (ALL / CHOOSE)
    remaining_credits: int  # credits still needed (CREDITS)

    @property
    def satisfied(self) -> bool:
        return self.remaining_count == 0 and self.remaining_credits == 0


@dataclass(frozen=True)
class ProgramProgress:
    program: Program
    requirements: tuple[RequirementProgress, ...]

    @property
    def satisfied(self) -> bool:
        return all(r.satisfied for r in self.requirements)

    @property
    def satisfied_count(self) -> int:
        return sum(r.satisfied for r in self.requirements)


def evaluate_program(
    program: Program, passed_course_ids: Iterable[str], catalog: Catalog
) -> ProgramProgress:
    passed = sorted(set(passed_course_ids))
    used: set[str] = set()
    results: list[RequirementProgress] = []

    for requirement in program.requirements:
        progress = _evaluate_requirement(requirement, passed, used, catalog)
        used.update(progress.applied)
        results.append(progress)

    return ProgramProgress(program=program, requirements=tuple(results))


def _evaluate_requirement(
    requirement: Requirement, passed: list[str], used: set[str], catalog: Catalog
) -> RequirementProgress:
    matcher = requirement.matcher

    if requirement.kind is RequirementKind.ALL:
        required = sorted(matcher.courses)
        applied = tuple(c for c in required if c in passed and c not in used)
        missing = tuple(c for c in required if c not in applied)
        return RequirementProgress(requirement, applied, missing, len(missing), 0)

    candidates = []
    for course_id in passed:
        course = catalog.get(course_id)
        if course_id not in used and course is not None and matcher.matches(course):
            candidates.append(course)

    if requirement.kind is RequirementKind.CHOOSE:
        applied = tuple(c.course_id for c in candidates[: requirement.count])
        remaining = requirement.count - len(applied)
        return RequirementProgress(requirement, applied, (), remaining, 0)

    # CREDITS
    earned, chosen = 0, []
    for course in candidates:
        if earned >= requirement.credits:
            break
        chosen.append(course.course_id)
        earned += course.credits
    remaining_credits = max(0, requirement.credits - earned)
    return RequirementProgress(requirement, tuple(chosen), (), 0, remaining_credits)
