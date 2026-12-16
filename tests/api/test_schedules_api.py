"""API tests for the schedule builder (POST /schedules/generate)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from heelplan.api.main import create_app
from heelplan.config import Settings


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    app = create_app(Settings(simulation_history_hours=30, log_level="WARNING"))
    with TestClient(app) as test_client:
        yield test_client


def test_generate_schedules(client: TestClient) -> None:
    response = client.post(
        "/schedules/generate",
        json={
            "term": "Spring 2027",
            "courses": ["COMP 210", "MATH 232"],
            "preferences": {"earliest_start": "10:00", "free_days": "F"},
            "limit": 3,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["missing_courses"] == []
    assert body["combinations_found"] >= 1
    best = body["schedules"][0]
    assert {s["course_id"] for s in best["sections"]} == {"COMP 210", "MATH 232"}
    penalties = [s["penalty"] for s in body["schedules"]]
    assert penalties == sorted(penalties)


def test_generate_schedules_errors(client: TestClient) -> None:
    ok = {"term": "Spring 2027", "courses": ["COMP 210"]}
    assert (
        client.post("/schedules/generate", json={**ok, "courses": ["COMP 999"]}).status_code == 404
    )
    assert client.post("/schedules/generate", json={**ok, "term": "Winter"}).status_code == 422
    bad_day = {**ok, "preferences": {"free_days": "X"}}
    assert client.post("/schedules/generate", json=bad_day).status_code == 422
