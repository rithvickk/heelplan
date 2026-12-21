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
    ("POST", "/plans/generate", {**PLAN, "target_graduation": "Fall 2030"}),
    ("POST", "/plans/generate", {**PLAN, "target_graduation": "Spring 2020"}),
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


TRACKER_TEXT = (
    "Computer Science (BS) Second Major 2026 Fall\n"
    "∆ Satisfied: Aesthetic and Interpretive Analysis\n"
    "COMP 110 INTRO PROGRAMMING 3.00 2026 Fall A\n"
    "COMP 210 ANALYSIS OF DATA 3.00 2027 Spr\n"
)


def test_tracker_import_matches(client: TestClient, browser: BrowserApp) -> None:
    body = {"text": TRACKER_TEXT}
    api = client.post("/tracker/import", json=body)
    status, text = browser.handle("POST", "/tracker/import", json.dumps(body))
    assert api.status_code == status == 200
    assert api.json() == json.loads(text)
    data = api.json()
    assert data["programs"] == ["COMPUTER-SCIENCE-MAJOR-BS"]
    assert data["satisfied_requirements"] == ["UNC-GENED-IDEAS-2025:fc-aesth"]
    assert data["next_term"] == "Fall 2027"


def test_plan_honours_self_reported_requirements(client: TestClient) -> None:
    key = "UNC-GENED-IDEAS-2025:fc-aesth"
    plan = client.post("/plans/generate", json={**PLAN, "satisfied_requirements": [key]}).json()
    gen_ed = next(p for p in plan["progress"] if p["program_id"] == "UNC-GENED-IDEAS-2025")
    aesth = next(r for r in gen_ed["requirements"] if r["id"] == "fc-aesth")
    assert aesth["satisfied"] and aesth["self_reported"]
    labels = [i["label"] for s in plan["semesters"] for i in s["items"]]
    assert not any("FC-AESTH" in label for label in labels)


def test_in_progress_grade_is_accepted(client: TestClient) -> None:
    completed = [{"course_id": "COMP 110", "grade": "IP"}]
    response = client.post("/plans/generate", json={**PLAN, "completed_courses": completed})
    assert response.status_code == 200


def test_electives_prefer_the_programs_home_department(client: TestClient) -> None:
    # CS B.A. electives are a list of 40 that also allows a few PHYS/LING/INLS courses.
    body = {**PLAN, "programs": ["COMPUTER-SCIENCE-MAJOR-BA"]}
    plan = client.post("/plans/generate", json=body).json()
    electives = [
        i["course_id"]
        for s in plan["semesters"]
        for i in s["items"]
        if i["course_id"] and any("elective" in r for r in i["reasons"])
    ]
    assert electives
    assert all(c.startswith("COMP") for c in electives), electives


def test_business_electives_and_outside_hours_are_checkable(client: TestClient) -> None:
    # A BSBA student with CS courses: those count toward "15 hours outside Kenan-Flagler",
    # and business electives are real upper-level BUSI courses, not placeholders.
    completed = [
        {"course_id": c, "grade": "A"}
        for c in ("COMP 110", "COMP 210", "COMP 211", "COMP 301", "COMP 283", "MATH 231")
    ]
    body = {
        **PLAN,
        "programs": ["BUSINESS-ADMINISTRATION-MAJOR-BSBA"],
        "class_year": 2,
        "completed_courses": completed,
    }
    plan = client.post("/plans/generate", json=body).json()
    bsba = plan["progress"][0]["requirements"]
    outside = next(r for r in bsba if "Outside" in r["name"])
    assert outside["satisfied"]
    electives = [
        i
        for s in plan["semesters"]
        for i in s["items"]
        if any("Business Electives" in r for r in i["reasons"])
    ]
    assert electives and all(i["course_id"].startswith("BUSI") for i in electives)
    assert sum(i["credits"] for i in electives) >= 19.5


def test_four_year_plan_finishes_on_time(client: TestClient) -> None:
    # Reflection & Integration gen eds double-count with other courses: they must not add
    # a semester of extra courses.
    plan = client.post("/plans/generate", json=PLAN).json()
    assert plan["on_track"], plan["warnings"]
    assert plan["projected_graduation"] == plan["expected_graduation"] == "Spring 2031"


def test_late_plan_offers_a_heavier_load(client: TestClient) -> None:
    body = {**PLAN, "max_credits_per_semester": 12}  # 8 x 12 = 96 credits: not enough
    plan = client.post("/plans/generate", json=body).json()
    assert not plan["on_track"]
    assert plan["suggested_max_credits"] == 15
    assert any("15 credits per semester" in w for w in plan["warnings"])
    # 6 semesters can't fit the prerequisite chain at any load, so no suggestion.
    body = {**PLAN, "target_graduation": "Spring 2030"}
    plan = client.post("/plans/generate", json=body).json()
    assert plan["suggested_max_credits"] is None
    assert any("Even 18 credits" in w for w in plan["warnings"])


def test_placeholders_come_with_course_ideas(client: TestClient) -> None:
    plan = client.post("/plans/generate", json=PLAN).json()
    items = [i for s in plan["semesters"] for i in s["items"]]
    gen_eds = [i for i in items if (i["requirement"] or "").startswith("UNC-GENED")]
    assert gen_eds and all(i["options"] for i in gen_eds)
    option = gen_eds[0]["options"][0]
    assert option["title"] and option["credits"] > 0 and option["gen_eds"]
    planned = {i["course_id"] for i in items if i["course_id"]}
    assert not planned & {o["course_id"] for i in items for o in i["options"]}


def test_class_search_sections_and_offered_courses(client: TestClient) -> None:
    offered = client.get("/schedules/offered").json()
    spring = next(o for o in offered if o["term"] == "Spring 2027")
    assert len(spring["courses"]) > 500 and "COMP 210" in spring["courses"]
    sections = client.get("/courses/COMP/210/sections", params={"term": "Spring 2027"}).json()
    assert sections and all(s["instructor"] == "Not published" for s in sections)
    assert any(s["available_seats"] is not None and s["seats_as_of"] for s in sections)


def test_waitlist_demo_lists_only_simulated_sections(client: TestClient) -> None:
    rows = client.get("/enrollment/sections").json()
    assert 0 < len(rows) <= 11
    assert all(r["snapshot"] is not None for r in rows)
