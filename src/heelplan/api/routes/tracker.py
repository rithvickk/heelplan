"""Import a Tar Heel Tracker (UNC's degree audit) to pre-fill the planner.

The browser extracts the PDF's text and posts only that; nothing is stored.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from heelplan.api.container import AppContainer, get_container
from heelplan.api.schemas import TrackerImportOut, TrackerTextIn
from heelplan.ingest.tar_heel_tracker import parse_tracker, to_import

router = APIRouter(prefix="/tracker", tags=["planning"])
Container = Annotated[AppContainer, Depends(get_container)]


@router.post("/import", response_model=TrackerImportOut)
def import_tracker(body: TrackerTextIn, container: Container) -> TrackerImportOut:
    report = parse_tracker(body.text)
    result = to_import(
        report,
        container.catalog,
        container.programs,
        container.settings.default_gen_ed_program,
    )
    return TrackerImportOut.from_domain(result)
