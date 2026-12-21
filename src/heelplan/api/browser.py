"""Serve the web UI's API calls inside a web browser, with no HTTP server.

The public demo on GitHub Pages runs HeelPlan's Python code in the visitor's browser
with Pyodide (CPython compiled to WebAssembly). There is no server to send requests
to, so the page hands each request to :meth:`BrowserApp.handle` instead of calling
``fetch``.

This adapter covers the endpoints the web UI uses. It calls the *same route
functions* FastAPI calls, with the same Pydantic validation, so the demo and the
real API can't drift apart. ``tests/api/test_browser.py`` checks that they agree.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, unquote

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from heelplan.api.container import AppContainer, build_container
from heelplan.api.routes import catalog, enrollment, plans, programs, schedules, tracker
from heelplan.api.schemas import (
    DelayPlanIn,
    ScheduleRequestIn,
    StudentProfileIn,
    TrackerTextIn,
)
from heelplan.config import Settings

Params = dict[str, list[str]]
Handler = Callable[[AppContainer, re.Match[str], Params, Any], Any]


def _insight(c: AppContainer, m: re.Match[str], q: Params, _: Any) -> Any:
    schedule = q.get("schedule", [])
    if len(schedule) > 10:
        raise HTTPException(status_code=422, detail="At most 10 schedule sections")
    return enrollment.section_insight(unquote(m["section_id"]), c, schedule)


def _courses(c: AppContainer, _m: re.Match[str], q: Params, _b: Any) -> Any:
    def one(name: str) -> str | None:
        return q[name][0] if name in q else None

    def num(name: str) -> int | None:
        value = one(name)
        return int(value) if value is not None else None

    return catalog.list_courses(
        c,
        q=one("q"),
        subject=one("subject"),
        gen_ed=one("gen_ed"),
        min_credits=num("min_credits"),
        max_credits=num("max_credits"),
        min_level=num("min_level"),
        max_level=num("max_level"),
    )


_ROUTES: list[tuple[str, re.Pattern[str], Handler]] = [
    ("GET", re.compile(r"/programs"), lambda c, m, q, b: programs.list_programs(c)),
    ("GET", re.compile(r"/courses"), _courses),
    ("GET", re.compile(r"/courses/subjects"), lambda c, m, q, b: catalog.list_subjects(c)),
    (
        "GET",
        re.compile(r"/courses/(?P<s>[^/]+)/(?P<n>[^/]+)/impact"),
        lambda c, m, q, b: catalog.course_impact(m["s"], m["n"], c),
    ),
    (
        "POST",
        re.compile(r"/plans/generate"),
        lambda c, m, q, b: plans.generate_plan(StudentProfileIn.model_validate(b), c),
    ),
    (
        "POST",
        re.compile(r"/plans/delay"),
        lambda c, m, q, b: plans.delay(DelayPlanIn.model_validate(b), c),
    ),
    (
        "POST",
        re.compile(r"/schedules/generate"),
        lambda c, m, q, b: schedules.generate(ScheduleRequestIn.model_validate(b), c),
    ),
    (
        "GET",
        re.compile(r"/enrollment/sections"),
        lambda c, m, q, b: enrollment.list_availability(c),
    ),
    ("GET", re.compile(r"/enrollment/sections/(?P<section_id>[^/]+)/insight"), _insight),
    ("GET", re.compile(r"/schedules/offered"), lambda c, m, q, b: schedules.offered(c)),
    (
        "POST",
        re.compile(r"/tracker/import"),
        lambda c, m, q, b: tracker.import_tracker(TrackerTextIn.model_validate(b), c),
    ),
]


class BrowserApp:
    def __init__(self, settings: Settings) -> None:
        self.container = build_container(settings)

    def handle(self, method: str, url: str, body: str | None = None) -> tuple[int, str]:
        """Answer one request. Returns (HTTP status, JSON text), just like a server would."""
        path, _, query = url.partition("?")
        params = parse_qs(query)
        found = _find_route(method, path)
        if found is None:
            return 404, json.dumps({"detail": "Not Found"})
        handler, match = found
        try:
            payload = json.loads(body) if body else None
            result = handler(self.container, match, params, payload)
        except HTTPException as exc:
            return exc.status_code, json.dumps({"detail": exc.detail})
        except ValidationError as exc:
            errors = exc.errors(include_url=False, include_context=False, include_input=False)
            return 422, json.dumps({"detail": errors}, default=str)
        except (ValueError, json.JSONDecodeError) as exc:
            return 422, json.dumps({"detail": str(exc)})
        return 200, json.dumps(_jsonable(result))


def _find_route(method: str, path: str) -> tuple[Handler, re.Match[str]] | None:
    for route_method, pattern, handler in _ROUTES:
        match = pattern.fullmatch(path.rstrip("/") or "/")
        if route_method == method.upper() and match:
            return handler, match
    return None


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value
