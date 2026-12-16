"""Application wiring: build every long-lived object once, at startup.

This is "dependency injection by hand". Routes ask for the container instead of
constructing catalogs or planners themselves, so tests can build a container from
test data and the routes never know the difference.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Request

from heelplan.catalog.catalog import Catalog
from heelplan.config import Settings
from heelplan.enrollment.history import EnrollmentHistory
from heelplan.enrollment.monitor import poll_once
from heelplan.enrollment.sources import (
    EnrollmentSource,
    ManualClock,
    SimulatedEnrollmentSource,
    utc_now,
)
from heelplan.enrollment.watchlist import LoggingNotifier, NotificationDispatcher, Watchlist
from heelplan.ingest.json_loader import load_catalog, load_programs
from heelplan.planning.planner import DegreePlanner
from heelplan.prerequisites.graph import DependencyGraph
from heelplan.requirements.models import Program

logger = logging.getLogger(__name__)


@dataclass
class AppContainer:
    settings: Settings
    catalog: Catalog
    programs: dict[str, Program]
    planner: DegreePlanner
    graph: DependencyGraph
    history: EnrollmentHistory
    watchlist: Watchlist
    dispatcher: NotificationDispatcher
    source: EnrollmentSource
    clock: ManualClock | None  # only for the simulated source


def build_container(settings: Settings) -> AppContainer:
    catalog, seeds = load_catalog(settings.data_dir)
    programs = load_programs(settings.data_dir)
    planner = DegreePlanner(catalog, programs, settings.default_gen_ed_program)
    graph = DependencyGraph.from_courses(catalog.courses())
    history, watchlist = EnrollmentHistory(), Watchlist()
    dispatcher = NotificationDispatcher(LoggingNotifier())

    if settings.enrollment_source != "simulated":
        raise ValueError(
            f"Unknown enrollment source {settings.enrollment_source!r}. Only 'simulated' "
            "exists until authorized data access is granted (docs/data-sources.md)."
        )
    hours = settings.simulation_history_hours
    clock = ManualClock(utc_now() - timedelta(hours=hours))
    source = SimulatedEnrollmentSource(seeds, seed=settings.simulation_seed, clock=clock)

    # Pre-generate some simulated history so trends and insights have data to show.
    section_ids = [s.section_id for s in seeds]
    for _ in range(hours):
        poll_once(source, history, watchlist, dispatcher, section_ids)
        clock.advance(timedelta(hours=1))

    logger.info(
        "Loaded %d courses, %d sections, %d programs",
        len(catalog),
        len(catalog.sections()),
        len(programs),
    )
    return AppContainer(
        settings, catalog, programs, planner, graph, history, watchlist, dispatcher, source, clock
    )


def get_container(request: Request) -> AppContainer:
    container: AppContainer = request.app.state.container
    return container
