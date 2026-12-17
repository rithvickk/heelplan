"""Catalog endpoints: search courses, view one course, list its sections."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from heelplan.api.container import AppContainer, get_container
from heelplan.api.schemas import CourseImpactOut, CourseOut, SectionOut, SubjectOut
from heelplan.catalog.search import search_courses
from heelplan.common import Term
from heelplan.planning.impact import blocked_by

router = APIRouter(prefix="/courses", tags=["catalog"])
Container = Annotated[AppContainer, Depends(get_container)]


@router.get("", response_model=list[CourseOut])
def list_courses(
    container: Container,
    q: Annotated[str | None, Query(max_length=100, description="Text in ID or title")] = None,
    subject: Annotated[str | None, Query(max_length=5)] = None,
    gen_ed: Annotated[str | None, Query(max_length=20)] = None,
    min_credits: Annotated[int | None, Query(ge=0, le=12)] = None,
    max_credits: Annotated[int | None, Query(ge=0, le=12)] = None,
    min_level: Annotated[int | None, Query(ge=0, le=999)] = None,
    max_level: Annotated[int | None, Query(ge=0, le=999)] = None,
) -> list[CourseOut]:
    try:
        courses = search_courses(
            container.catalog.courses(),
            query=q,
            subject=subject,
            gen_ed=gen_ed,
            min_credits=min_credits,
            max_credits=max_credits,
            min_level=min_level,
            max_level=max_level,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return [CourseOut.from_domain(c) for c in courses]


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(container: Container) -> list[SubjectOut]:
    """Every subject code with how many courses it has, for course pickers."""
    counts: dict[str, int] = {}
    for course in container.catalog.courses():
        counts[course.subject] = counts.get(course.subject, 0) + 1
    return [SubjectOut(subject=s, course_count=n) for s, n in sorted(counts.items())]


@router.get("/{subject}/{number}", response_model=CourseOut)
def get_course(subject: str, number: str, container: Container) -> CourseOut:
    course = container.catalog.get(f"{subject} {number}")
    if course is None:
        raise HTTPException(status_code=404, detail=f"Course {subject} {number} not found")
    return CourseOut.from_domain(course)


@router.get("/{subject}/{number}/sections", response_model=list[SectionOut])
def list_sections(
    subject: str,
    number: str,
    container: Container,
    term: Annotated[str | None, Query(examples=["Spring 2027"])] = None,
) -> list[SectionOut]:
    course = container.catalog.get(f"{subject} {number}")
    if course is None:
        raise HTTPException(status_code=404, detail=f"Course {subject} {number} not found")
    try:
        parsed_term = Term.parse(term) if term else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return [
        SectionOut.from_domain(s) for s in container.catalog.sections(course.course_id, parsed_term)
    ]


@router.get("/{subject}/{number}/impact", response_model=CourseImpactOut)
def course_impact(subject: str, number: str, container: Container) -> CourseImpactOut:
    """Which courses depend on this one, and how many terms after it each can start."""
    course = container.catalog.get(f"{subject} {number}")
    if course is None:
        raise HTTPException(status_code=404, detail=f"Course {subject} {number} not found")
    blocked = blocked_by(container.graph, course.course_id)
    titles = {c.course_id: c.title for c in container.catalog.courses()}
    return CourseImpactOut.from_domain(course.course_id, blocked, titles)
