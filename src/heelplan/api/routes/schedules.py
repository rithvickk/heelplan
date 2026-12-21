"""Schedule builder: every conflict-free set of sections for a term, ranked."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from heelplan.api.container import AppContainer, get_container
from heelplan.api.schemas import OfferedTermOut, ScheduleRequestIn, ScheduleSearchOut
from heelplan.common import Term
from heelplan.enrollment.models import SeatStatus
from heelplan.scheduling.generator import generate_schedules

router = APIRouter(prefix="/schedules", tags=["schedules"])
Container = Annotated[AppContainer, Depends(get_container)]


@router.post("/generate", response_model=ScheduleSearchOut)
def generate(body: ScheduleRequestIn, container: Container) -> ScheduleSearchOut:
    try:
        term = Term.parse(body.term)
        preferences = body.preferences.to_domain()
        unknown = [c for c in body.courses if container.catalog.get(c) is None]
        if unknown:
            raise HTTPException(status_code=404, detail=f"Unknown course(s): {', '.join(unknown)}")
        wanted = {c.upper() for c in body.courses}
        sections = [s for course_id in wanted for s in container.catalog.sections(course_id, term)]
        full: set[str] = set()
        if body.preferences.avoid_full_sections:
            for section in sections:
                snap = container.history.latest(section.section_id)
                no_seats = section.available_seats == 0  # Class Search snapshot
                if no_seats or (snap is not None and snap.status is not SeatStatus.OPEN):
                    full.add(section.section_id)
        result = generate_schedules(
            body.courses, sections, preferences, full_section_ids=full, limit=body.limit
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ScheduleSearchOut.from_domain(result)


@router.get("/offered", response_model=list[OfferedTermOut])
def offered(container: Container) -> list[OfferedTermOut]:
    """Terms with section data and the courses offered in each (for course pickers)."""
    return [
        OfferedTermOut(term=str(term), courses=sorted(container.catalog.offered_in(term)))
        for term in container.catalog.section_terms()
    ]
