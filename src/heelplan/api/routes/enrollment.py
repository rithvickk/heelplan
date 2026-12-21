"""Enrollment endpoints: availability, waitlist insights, watchlists.

All data is SIMULATED until authorized access exists (docs/data-sources.md).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from heelplan.api.container import AppContainer, get_container
from heelplan.api.schemas import (
    ChangeOut,
    InsightOut,
    PollOut,
    SectionAvailabilityOut,
    SectionOut,
    SnapshotOut,
    WatchIn,
)
from heelplan.enrollment.insights import build_insight
from heelplan.enrollment.monitor import poll_once

router = APIRouter(prefix="/enrollment", tags=["enrollment"])
Container = Annotated[AppContainer, Depends(get_container)]


@router.get("/sections", response_model=list[SectionAvailabilityOut])
def list_availability(container: Container) -> list[SectionAvailabilityOut]:
    result = []
    for section in container.catalog.sections():
        snap = container.history.latest(section.section_id)
        if snap is None:  # only the (simulated) sections the insight demo tracks
            continue
        result.append(
            SectionAvailabilityOut(
                section=SectionOut.from_domain(section),
                snapshot=SnapshotOut.from_domain(snap) if snap else None,
            )
        )
    return result


@router.get("/sections/{section_id}/history", response_model=list[SnapshotOut])
def section_history(section_id: str, container: Container) -> list[SnapshotOut]:
    if container.catalog.section(section_id) is None:
        raise HTTPException(status_code=404, detail=f"Section {section_id} not found")
    return [SnapshotOut.from_domain(s) for s in container.history.snapshots(section_id)]


@router.get("/sections/{section_id}/insight", response_model=InsightOut)
def section_insight(
    section_id: str,
    container: Container,
    schedule: Annotated[
        list[str] | None, Query(max_length=10, description="Section IDs already in your schedule")
    ] = None,
) -> InsightOut:
    section = container.catalog.section(section_id)
    if section is None:
        raise HTTPException(status_code=404, detail=f"Section {section_id} not found")
    current = [s for sid in (schedule or []) if (s := container.catalog.section(sid))]
    siblings = container.catalog.sections(section.course_id, section.term)
    insight = build_insight(section, container.history, siblings, current)
    return InsightOut.from_domain(insight)


@router.post("/watchlist", status_code=201)
def watch(body: WatchIn, container: Container) -> dict[str, list[str]]:
    if container.catalog.section(body.section_id) is None:
        raise HTTPException(status_code=404, detail=f"Section {body.section_id} not found")
    container.watchlist.subscribe(body.user_id, body.section_id)
    return {"watching": container.watchlist.sections_for(body.user_id)}


@router.delete("/watchlist", status_code=200)
def unwatch(body: WatchIn, container: Container) -> dict[str, list[str]]:
    container.watchlist.unsubscribe(body.user_id, body.section_id)
    return {"watching": container.watchlist.sections_for(body.user_id)}


@router.post("/simulate/poll", response_model=PollOut)
def simulate_poll(
    container: Container,
    hours: Annotated[int, Query(ge=1, le=48)] = 1,
) -> PollOut:
    """DEV ONLY: advance simulated time and run polling cycles (what Celery will do)."""
    if container.clock is None or container.settings.environment == "production":
        raise HTTPException(status_code=404, detail="Not available")
    section_ids = [s.section_id for s in container.catalog.sections()]
    changes, recorded, sent, error = [], 0, 0, None
    for _ in range(hours):
        container.clock.advance(timedelta(hours=1))
        result = poll_once(
            container.source,
            container.history,
            container.watchlist,
            container.dispatcher,
            section_ids,
        )
        changes.extend(result.changes)
        recorded += result.snapshots_recorded
        sent += len(result.notifications)
        error = result.error or error
    return PollOut(
        simulated_time=container.clock(),
        snapshots_recorded=recorded,
        changes=[ChangeOut.from_domain(c) for c in changes],
        notifications_sent=sent,
        error=error,
    )
