"""The in-browser adapter (used by the GitHub Pages demo) must agree with the real API."""

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from heelplan.api.browser import BrowserApp
from heelplan.api.main import create_app
from heelplan.config import Settings

SETTINGS = Settings(simulation_history_hours=24, log_level="WARNING")


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app(SETTINGS)) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def browser() -> BrowserApp:
    return BrowserApp(SETTINGS)


PLAN = {"programs": ["COMPUTER-SCIENCE-MAJOR-BS"], "class_year": 1, "next_term": "Fall 2027"}
SEMESTERS = [
    {"term": "Fall 2027", "courses": ["COMP 110"]},
    {"term": "Spring 2028", "courses": ["COMP 210"]},
    {"term": "Fall 2028", "courses": ["COMP 211"]},
]

CASES = [
    ("GET", "/programs", None),
    ("GET", "/courses?subject=COMP&min_level=400", None),
    ("GET", "/courses?min_credits=4&max_credits=1", None),
    ("GET", "/courses/COMP/210/impact", None),
    ("GET", "/courses/COMP/999/impact", None),
    ("POST", "/plans/generate", PLAN),
    ("POST", "/plans/generate", {**PLAN, "programs": ["NOPE"]}),
    ("POST", "/plans/generate", {**PLAN, "next_term": "Someday"}),
    ("POST", "/plans/delay", {"course_id": "COMP 210", "semesters": SEMESTERS}),
    ("POST", "/schedules/generate", {"term": "Spring 2027", "courses": ["COMP 210", "MATH 232"]}),
    ("GET", "/nope", None),
]


@pytest.mark.parametrize(("method", "url", "body"), CASES)
def test_browser_matches_real_api(
    client: TestClient, browser: BrowserApp, method: str, url: str, body: object
) -> None:
    expected = client.request(method, url, json=body)
    status, text = browser.handle(method, url, json.dumps(body) if body is not None else None)
    assert status == expected.status_code
    if status == 200:
        assert json.loads(text) == expected.json()


def test_browser_validation_errors_are_422_lists(browser: BrowserApp) -> None:
    status, text = browser.handle("POST", "/plans/generate", json.dumps({"class_year": 9}))
    assert status == 422
    assert all("msg" in error for error in json.loads(text)["detail"])


def test_browser_enrollment_endpoints(browser: BrowserApp) -> None:
    status, text = browser.handle("GET", "/enrollment/sections")
    assert status == 200
    section_id = json.loads(text)[0]["section"]["section_id"]
    status, text = browser.handle(
        "GET", f"/enrollment/sections/{section_id}/insight?schedule=2027SP-COMP210-001"
    )
    assert status == 200
    assert json.loads(text)["actions"]
    assert browser.handle("GET", "/enrollment/sections/NOPE/insight")[0] == 404
