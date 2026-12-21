"""Planning endpoints: generate a plan to graduation, or validate a student-built one.

Neither endpoint stores anything yet. Saving plans needs user accounts (Phase 3)
and a database (Phase 2).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from heelplan.api.container import AppContainer, get_container
from heelplan.api.schemas import (
    DelayPlanIn,
    DelayPlanOut,
    PlanIssueOut,
    PlanOut,
    StudentProfileIn,
    ValidatePlanIn,
)
from heelplan.catalog.catalog import UnknownCourseError
from heelplan.common import Grade, Term
from heelplan.planning.impact import delay_in_plan
from heelplan.planning.planner import UnknownProgramError, best_grades
from heelplan.planning.validation import validate_plan

router = APIRouter(prefix="/plans", tags=["planning"])
Container = Annotated[AppContainer, Depends(get_container)]


@router.post("/generate", response_model=PlanOut)
def generate_plan(body: StudentProfileIn, container: Container) -> PlanOut:
    try:
        profile = body.to_domain()
        plan = container.planner.generate(profile)
    except UnknownProgramError as exc:
        raise HTTPException(status_code=404, detail=exc.args[0]) from exc
    except ValueError as exc:  # bad grade / term / course ID typed by the user
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return PlanOut.from_domain(plan, container.catalog)


@router.post("/validate", response_model=list[PlanIssueOut])
def validate(body: ValidatePlanIn, container: Container) -> list[PlanIssueOut]:
    try:
        grades: dict[str, Grade] = best_grades(c.to_domain() for c in body.completed_courses)
        semesters = [(Term.parse(s.term), s.courses) for s in body.semesters]
        issues = validate_plan(semesters, grades, container.catalog, body.max_credits_per_semester)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return [PlanIssueOut.from_domain(i) for i in issues]


@router.post("/delay", response_model=DelayPlanOut)
def delay(body: DelayPlanIn, container: Container) -> DelayPlanOut:
    """Push one course back a term, cascade to everything that depends on it, re-validate."""
    try:
        grades = best_grades(c.to_domain() for c in body.completed_courses)
        semesters = [(Term.parse(s.term), s.courses) for s in body.semesters]
        result = delay_in_plan(
            semesters, body.course_id, grades, container.catalog, container.graph
        )
        issues = validate_plan(
            result.semesters, grades, container.catalog, body.max_credits_per_semester
        )
    except UnknownCourseError as exc:
        raise HTTPException(status_code=404, detail=f"Course {exc.args[0]} not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return DelayPlanOut.from_domain(result, issues)
