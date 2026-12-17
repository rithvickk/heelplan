"""FastAPI application factory.

Run locally:  uvicorn heelplan.api.main:create_app --factory --reload
Then open:    http://127.0.0.1:8000        (simple web UI)
              http://127.0.0.1:8000/docs   (interactive API docs, generated from schemas)
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from heelplan import __version__
from heelplan.api.container import build_container
from heelplan.api.routes import catalog, enrollment, plans, programs, schedules, tracker
from heelplan.config import Settings
from heelplan.planning.models import DISCLAIMER

_WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    app = FastAPI(title="HeelPlan API", version=__version__, description=DISCLAIMER)
    app.state.container = build_container(settings)

    for module in (catalog, programs, plans, schedules, enrollment, tracker):
        app.include_router(module.router)

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(_WEB_DIR / "index.html")

    return app
