"""API integration tests: real app, real routing and validation, sample data files.

The app is built once per test module (``scope="module"``) because loading data and
simulating history takes a moment. Tests must therefore not depend on each other.
"""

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


def test_health(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"


def test_index_page_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "HeelPlan" in response.text


def test_course_search(client: TestClient) -> None:
    response = client.get("/courses", params={"subject": "COMP", "min_level": 500})
    assert response.status_code == 200
    ids = [c["course_id"] for c in response.json()]
    assert ids and all(i.startswith("COMP ") and int(i.split()[1][:3]) >= 500 for i in ids)


def test_course_detail_and_404(client: TestClient) -> None:
    body = client.get("/courses/COMP/210").json()
    assert body["prerequisites"] == "COMP 110 (C or better) and MATH 231 (C or better)"
    assert client.get("/courses/COMP/999").status_code == 404


def test_invalid_query_is_422(client: TestClient) -> None:
    assert client.get("/courses", params={"min_credits": 99}).status_code == 422
    assert client.get("/courses", params={"min_credits": 4, "max_credits": 1}).status_code == 422


def test_generate_plan(client: TestClient) -> None:
    response = client.post(
        "/plans/generate",
        json={
            "programs": ["COMPUTER-SCIENCE-MAJOR-BS"],
            "class_year": 2,
            "next_term": "Fall 2027",
            "credits_earned": 30,
            "completed_courses": [
                {"course_id": "COMP 110", "grade": "A"},
                {"course_id": "MATH 231", "grade": "B+"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    plan = response.json()
    assert "not an official degree audit" in plan["disclaimer"]
    assert plan["projected_total_credits"] >= 120
    planned = [i["course_id"] for s in plan["semesters"] for i in s["items"]]
    assert "COMP 110" not in planned and "COMP 210" in planned
    assert {p["program_id"] for p in plan["progress"]} == {
        "COMPUTER-SCIENCE-MAJOR-BS",
        "UNC-GENED-IDEAS-2025",
    }


@pytest.mark.parametrize(
    ("patch", "status"),
    [
        ({"programs": ["NOPE"]}, 404),
        ({"next_term": "Autumn 2027"}, 422),
        ({"class_year": 9}, 422),
        ({"completed_courses": [{"course_id": "COMP 110", "grade": "Z"}]}, 422),
    ],
)
def test_generate_plan_rejects_bad_input(
    client: TestClient, patch: dict[str, object], status: int
) -> None:
    body = {
        "programs": ["COMPUTER-SCIENCE-MAJOR-BS"],
        "class_year": 1,
        "next_term": "Fall 2027",
        **patch,
    }
    assert client.post("/plans/generate", json=body).status_code == status


def test_validate_plan(client: TestClient) -> None:
    response = client.post(
        "/plans/validate",
        json={
            "semesters": [{"term": "Fall 2027", "courses": ["COMP 210"]}],
        },
    )
    assert response.status_code == 200
    assert any(i["severity"] == "error" for i in response.json())


def test_enrollment_insight_and_watchlist(client: TestClient) -> None:
    sections = client.get("/enrollment/sections").json()
    assert sections and all(s["snapshot"] for s in sections)
    section_id = sections[0]["section"]["section_id"]

    insight = client.get(f"/enrollment/sections/{section_id}/insight").json()
    assert insight["actions"] and "SIMULATED" in insight["data_notice"]

    watched = client.post(
        "/enrollment/watchlist", json={"user_id": "test-user", "section_id": section_id}
    )
    assert watched.status_code == 201 and section_id in watched.json()["watching"]
    assert (
        client.post(
            "/enrollment/watchlist", json={"user_id": "x", "section_id": "NOPE"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/enrollment/watchlist", json={"user_id": "<script>", "section_id": section_id}
        ).status_code
        == 422
    )


def test_simulated_poll_advances_time(client: TestClient) -> None:
    body = client.post("/enrollment/simulate/poll", params={"hours": 2}).json()
    assert body["snapshots_recorded"] > 0


def test_course_impact(client: TestClient) -> None:
    body = client.get("/courses/COMP/210/impact").json()
    assert body["course_id"] == "COMP 210"
    by_id = {b["course_id"]: b for b in body["blocked"]}
    assert by_id["COMP 211"]["semesters_after"] == 1
    assert by_id["COMP 211"]["direct"]
    assert by_id["COMP 211"]["title"]
    assert client.get("/courses/COMP/999/impact").status_code == 404


def test_delay_course_in_plan(client: TestClient) -> None:
    response = client.post(
        "/plans/delay",
        json={
            "course_id": "comp210",
            "completed_courses": [
                {"course_id": "MATH 231", "grade": "A"},
                {"course_id": "COMP 283", "grade": "A"},
            ],
            "semesters": [
                {"term": "Fall 2027", "courses": ["COMP 110"]},
                {"term": "Spring 2028", "courses": ["COMP 210"]},
                {"term": "Fall 2028", "courses": ["COMP 211"]},
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert [s["course_id"] for s in body["shifts"]] == ["COMP 210", "COMP 211"]
    assert body["graduation_delayed"]
    assert body["new_last_term"] == "Spring 2029"
    assert not [i for i in body["issues"] if i["severity"] == "error"]


def test_delay_rejects_course_not_in_plan(client: TestClient) -> None:
    payload = {"course_id": "COMP 301", "semesters": [{"term": "Fall 2027", "courses": []}]}
    assert client.post("/plans/delay", json=payload).status_code == 422
    payload["course_id"] = "COMP 999"
    assert client.post("/plans/delay", json=payload).status_code == 404


def test_subjects_and_program_course_lists(client: TestClient) -> None:
    subjects = {s["subject"]: s["course_count"] for s in client.get("/courses/subjects").json()}
    assert subjects["COMP"] > 20
    programs = {p["id"]: p for p in client.get("/programs").json()}
    cs = programs["COMPUTER-SCIENCE-MAJOR-BS"]
    listed = {c["course_id"]: c for r in cs["requirements"] for c in r["courses"]}
    assert listed["COMP 210"]["title"] == "Data Structures and Analysis"
    assert listed["COMP 210"]["credits"] == 3
    assert any(p["kind"] == "minor" for p in programs.values())


def test_programs_list_concentrations_and_families(client: TestClient) -> None:
    programs = {p["id"]: p for p in client.get("/programs").json()}
    data = programs["DATA-SCIENCE-MAJOR-BA"]
    (group,) = data["concentrations"]
    assert (group["id"], group["label"], group["required"]) == (
        "concentration",
        "Concentration",
        True,
    )
    names = [o["name"] for o in group["options"]]
    assert "Data Journalism" in names and len(names) == 7
    assert all(o["changes_requirements"] for o in group["options"])

    pathways = programs["COMPUTER-SCIENCE-MAJOR-BS"]["concentrations"][0]
    assert not pathways["required"]
    assert not any(o["changes_requirements"] for o in pathways["options"])  # suggestions only

    chinese = programs["ASIAN-STUDIES-MAJOR-BA-CHINESE-CONCENTRATION"]
    assert chinese["family"] == "Asian Studies Major, B.A."
    assert chinese["variant"] == "Chinese Concentration"
    assert programs["BIOLOGY-MAJOR-BS"]["variant"] == "Standard"
    assert programs["ECONOMICS-MAJOR-BA"]["family"] is None


def test_plan_with_a_concentration_and_picks(client: TestClient) -> None:
    body = {
        "programs": ["DATA-SCIENCE-MAJOR-BA"],
        "class_year": 1,
        "next_term": "Fall 2027",
        "concentrations": {"DATA-SCIENCE-MAJOR-BA": {"concentration": "data-journalism"}},
    }
    plan = client.post("/plans/generate", json=body).json()
    assert plan["progress"][0]["name"] == "Data Science Major, B.A. (Data Journalism)"
    slots = [
        (s["term"], i)
        for s in plan["semesters"]
        for i in s["items"]
        if i["alternatives"] and i["kind"] == "placeholder"
    ]
    assert slots, "open slots offer courses to pick from"
    term, slot = slots[0]
    choice = slot["alternatives"][0]
    assert set(choice) == {"course_id", "title", "credits", "needs", "later"}

    body["picks"] = [
        {"course_id": choice["course_id"], "requirement": slot["requirement"], "term": term}
    ]
    picked = client.post("/plans/generate", json=body).json()
    placed = {i["course_id"]: s["term"] for s in picked["semesters"] for i in s["items"]}
    assert placed[choice["course_id"]] == term


def test_plan_rejects_an_unknown_concentration(client: TestClient) -> None:
    response = client.post(
        "/plans/generate",
        json={
            "programs": ["HISTORY-MAJOR-BA"],
            "class_year": 1,
            "next_term": "Fall 2027",
            "concentrations": {"HISTORY-MAJOR-BA": {"concentration": "mars"}},
        },
    )
    assert response.status_code == 422
    assert "mars" in response.json()["detail"]


def test_plan_moves_a_course_to_the_semester_asked_for(client: TestClient) -> None:
    body = {"programs": ["COMPUTER-SCIENCE-MAJOR-BS"], "class_year": 1, "next_term": "Fall 2027"}
    plan = client.post("/plans/generate", json=body).json()
    terms = [s["term"] for s in plan["semesters"]]
    first = next(i["course_id"] for i in plan["semesters"][0]["items"] if i["course_id"])
    target = terms[-2]
    body["placements"] = {first: target}
    moved = client.post("/plans/generate", json=body).json()
    placed = {i["course_id"]: s["term"] for s in moved["semesters"] for i in s["items"]}
    assert placed[first] == target
    assert not any(first in w for w in moved["warnings"])
