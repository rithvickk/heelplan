import pytest

from heelplan.catalog.catalog import Catalog
from heelplan.common import Season, Term
from heelplan.planning.models import CompletedCourse, ItemKind, Plan, StudentProfile
from heelplan.planning.planner import (
    GRADUATION_CREDITS,
    DegreePlanner,
    UnknownProgramError,
    semesters_until_graduation,
)
from heelplan.requirements.models import Program

FALL_2027 = Term(Season.FALL, 2027)


@pytest.fixture
def planner(catalog: Catalog, mini_major: Program, mini_gen_ed: Program) -> DegreePlanner:
    return DegreePlanner(
        catalog, {p.id: p for p in (mini_major, mini_gen_ed)}, default_gen_ed_id="GE"
    )


def _term_of(plan: Plan) -> dict[str, Term]:
    return {i.course_id: s.term for s in plan.semesters for i in s.items if i.course_id}


@pytest.mark.parametrize(
    ("year", "season", "expected"),
    [(1, Season.FALL, 8), (1, Season.SPRING, 7), (4, Season.SPRING, 1), (5, Season.FALL, 1)],
)
def test_semesters_until_graduation(year: int, season: Season, expected: int) -> None:
    assert semesters_until_graduation(year, Term(season, 2027)) == expected


def test_first_year_plan_respects_prerequisite_order(planner: DegreePlanner) -> None:
    plan = planner.generate(StudentProfile(("MINI",), 1, FALL_2027))
    when = _term_of(plan)
    assert when["COMP 110"] < when["COMP 210"] < when["COMP 211"]
    # COMP 455 was chosen as an elective; its prerequisites must come earlier.
    for course_id, term in when.items():
        if course_id in ("COMP 455",):
            assert when["COMP 210"] < term


def test_plan_reaches_graduation_credits_without_exceeding_cap(planner: DegreePlanner) -> None:
    plan = planner.generate(StudentProfile(("MINI",), 1, FALL_2027, max_credits_per_semester=15))
    assert plan.projected_total_credits >= GRADUATION_CREDITS
    assert all(s.credits <= 15 for s in plan.semesters)
    assert plan.on_track
    assert plan.projected_graduation == Term(Season.SPRING, 2031)


def test_fall_only_course_never_lands_in_spring(planner: DegreePlanner) -> None:
    plan = planner.generate(StudentProfile(("MINI",), 1, FALL_2027))
    for semester in plan.semesters:
        for item in semester.items:
            if item.course_id == "COMP 426":
                assert semester.term.season is Season.FALL


def test_completed_courses_are_not_replanned(planner: DegreePlanner) -> None:
    done = (CompletedCourse("COMP 110", "A"), CompletedCourse("MATH 231", "B"))
    plan = planner.generate(StudentProfile(("MINI",), 2, FALL_2027, completed=done))
    assert "COMP 110" not in _term_of(plan)
    assert "MATH 231" not in _term_of(plan)


def test_low_grade_triggers_retake_warning(planner: DegreePlanner) -> None:
    done = (CompletedCourse("COMP 110", "D"),)
    plan = planner.generate(StudentProfile(("MINI",), 1, FALL_2027, completed=done))
    assert "COMP 110" in _term_of(plan)
    assert any("retake" in w for w in plan.warnings)


def test_gen_ed_reuses_major_course_and_uses_placeholders(planner: DegreePlanner) -> None:
    plan = planner.generate(StudentProfile(("MINI",), 1, FALL_2027))
    labels = [i.label for s in plan.semesters for i in s.items if i.kind is ItemKind.PLACEHOLDER]
    assert any("Aesthetics" in label for label in labels)  # no FC-AESTH course exists
    assert not any(label.startswith("Quant") for label in labels)  # COMP 110 covers FC-QUANT


def test_corequisites_land_in_same_semester(catalog: Catalog) -> None:
    from heelplan.requirements.models import (
        CourseMatcher,
        ProgramKind,
        Requirement,
        RequirementKind,
    )

    physics = Program(
        "PHYS",
        "Physics",
        ProgramKind.MAJOR,
        "2025",
        (
            Requirement(
                "p", "Physics", RequirementKind.ALL, CourseMatcher(courses=frozenset({"PHYS 118"}))
            ),
        ),
    )
    plan = DegreePlanner(catalog, {"PHYS": physics}).generate(
        StudentProfile(("PHYS",), 1, FALL_2027)
    )
    when = _term_of(plan)
    assert when["PHYS 118"] == when["PHYS 118L"]
    assert when["MATH 231"] < when["PHYS 118"]


def test_reported_credits_include_ap_credit(planner: DegreePlanner) -> None:
    plan = planner.generate(StudentProfile(("MINI",), 1, FALL_2027, credits_earned=30))
    assert plan.credits_earned == 30


def test_senior_with_little_done_is_flagged_off_track(planner: DegreePlanner) -> None:
    plan = planner.generate(
        StudentProfile(("MINI",), 4, Term(Season.SPRING, 2028), extra_semesters_allowed=0)
    )
    assert not plan.on_track
    assert plan.warnings


def test_unknown_program_raises(planner: DegreePlanner) -> None:
    with pytest.raises(UnknownProgramError):
        planner.generate(StudentProfile(("NOPE",), 1, FALL_2027))


@pytest.mark.parametrize(
    "kwargs", [{"program_ids": ()}, {"class_year": 0}, {"max_credits_per_semester": 40}]
)
def test_invalid_profiles_rejected(kwargs: dict[str, object]) -> None:
    base: dict[str, object] = {"program_ids": ("MINI",), "class_year": 1, "next_term": FALL_2027}
    with pytest.raises(ValueError):
        StudentProfile(**{**base, **kwargs})  # type: ignore[arg-type]


# ----------------------------------------------------------------- gen-ed front-loading


def _placeholder_terms(plan: Plan, text: str) -> list[Term]:
    return [
        s.term
        for s in plan.semesters
        for i in s.items
        if i.kind is ItemKind.PLACEHOLDER and text in i.label
    ]


def _labels(plan: Plan) -> list[tuple[Term, list[str]]]:
    return [(s.term, sorted(i.label for i in s.items)) for s in plan.semesters]


def test_gen_ed_placeholders_are_front_loaded(planner: DegreePlanner) -> None:
    plan = planner.generate(StudentProfile(("MINI",), 1, FALL_2027))
    assert _placeholder_terms(plan, "Aesthetics") == [FALL_2027]


@pytest.mark.parametrize(
    "profile",
    [
        StudentProfile(("MINI",), 1, FALL_2027),
        StudentProfile(("MINI",), 1, FALL_2027, max_credits_per_semester=9),
        StudentProfile(("MINI",), 3, FALL_2027, extra_semesters_allowed=0),
        StudentProfile(("MINI",), 4, Term(Season.SPRING, 2028), max_credits_per_semester=6),
    ],
)
def test_front_loading_never_makes_the_plan_worse(
    planner: DegreePlanner, profile: StudentProfile, monkeypatch: pytest.MonkeyPatch
) -> None:
    improved = planner.generate(profile)
    monkeypatch.setattr("heelplan.planning.planner.FRONT_LOAD_LEVELS", (0,))
    plain = planner.generate(profile)

    def last(plan: Plan) -> Term | None:
        return plan.projected_graduation

    assert len(improved.warnings) <= len(plain.warnings)
    assert improved.on_track or not plain.on_track
    if last(improved) and last(plain):
        assert last(improved) <= last(plain)


def test_front_loading_falls_back_when_it_would_crowd_out_courses(
    planner: DegreePlanner, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One semester left at 6 credits: reserving gen-ed slots would leave no room for
    # the required courses, so the planner must keep the plain plan.
    profile = StudentProfile(
        ("MINI",),
        4,
        Term(Season.SPRING, 2028),
        completed=(CompletedCourse("COMP 110", "A"), CompletedCourse("COMP 210", "A")),
        max_credits_per_semester=6,
        extra_semesters_allowed=0,
    )
    improved = planner.generate(profile)
    monkeypatch.setattr("heelplan.planning.planner.FRONT_LOAD_LEVELS", (0,))
    assert _labels(improved) == _labels(planner.generate(profile))
    assert any(i.course_id == "COMP 211" for s in improved.semesters for i in s.items)
