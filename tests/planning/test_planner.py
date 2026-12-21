from dataclasses import replace

import pytest

from heelplan.catalog.catalog import Catalog
from heelplan.catalog.models import Course, Section
from heelplan.common import Grade, Season, Term
from heelplan.planning.models import (
    CompletedCourse,
    ItemKind,
    Plan,
    PlannedItem,
    StudentProfile,
)
from heelplan.planning.planner import (
    GRADUATION_CREDITS,
    DegreePlanner,
    UnknownProgramError,
    semesters_between,
    semesters_until_graduation,
)
from heelplan.prerequisites.expressions import AnyOf, CourseReq
from heelplan.requirements.models import (
    CourseMatcher,
    Program,
    ProgramKind,
    Requirement,
    RequirementKind,
)
from tests.conftest import make_course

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


# ------------------------------------------------------------- graduation target & choices


def test_target_graduation_sets_the_goal(planner: DegreePlanner) -> None:
    plan = planner.generate(
        StudentProfile(("MINI",), 1, FALL_2027, target_graduation=Term(Season.FALL, 2031))
    )
    assert plan.expected_graduation == Term(Season.FALL, 2031)
    assert semesters_between(FALL_2027, Term(Season.SPRING, 2028)) == 2


def test_late_plan_suggests_the_lightest_load_that_fits(planner: DegreePlanner) -> None:
    # 7 semesters to reach 120 credits: 15 a semester is too few, 18 is enough.
    profile = StudentProfile(("MINI",), 1, FALL_2027, target_graduation=Term(Season.SPRING, 2031))
    early = replace(profile, target_graduation=Term(Season.FALL, 2030))
    plan = planner.generate(early)
    assert not plan.on_track
    assert plan.suggested_max_credits == 18
    assert any("18 credits per semester" in w for w in plan.warnings)
    assert planner.generate(profile).suggested_max_credits is None


@pytest.mark.parametrize(
    "target", [Term(Season.SPRING, 2027), Term(Season.SUMMER, 2029)], ids=["past", "summer"]
)
def test_bad_graduation_targets_rejected(target: Term) -> None:
    with pytest.raises(ValueError):
        StudentProfile(("MINI",), 1, FALL_2027, target_graduation=target)


def _one_program_planner(courses: list[Course], *requirements: Requirement) -> DegreePlanner:
    program = Program("P", "P", ProgramKind.MAJOR, "2025-2026", requirements)
    return DegreePlanner(Catalog(courses, []), {"P": program})


def _planned(plan: Plan) -> set[str]:
    return {i.course_id for s in plan.semesters for i in s.items if i.course_id}


def test_credit_electives_prefer_full_size_courses() -> None:
    courses = [
        make_course("BUSI 301", 0),
        make_course("BUSI 302", 1),
        make_course("BUSI 303", 3),
        make_course("BUSI 304", 3),
    ]
    electives = Requirement(
        "el", "Electives", RequirementKind.CREDITS, CourseMatcher(subject="BUSI"), credits=6
    )
    plan = _one_program_planner(courses, electives).generate(StudentProfile(("P",), 4, FALL_2027))
    assert _planned(plan) == {"BUSI 303", "BUSI 304"}


def test_prerequisites_already_planned_cost_nothing() -> None:
    courses = [
        make_course("MATH 101"),
        make_course("PHYS 101"),
        make_course("COMP 400", prereq=CourseReq("PHYS 101")),
        make_course("COMP 401", prereq=CourseReq("MATH 101")),
    ]
    required = Requirement(
        "core", "Core", RequirementKind.ALL, CourseMatcher(courses=frozenset({"MATH 101"}))
    )
    elective = Requirement(
        "el", "Elective", RequirementKind.CHOOSE, CourseMatcher(subject="COMP"), count=1
    )
    plan = _one_program_planner(courses, required, elective).generate(
        StudentProfile(("P",), 3, FALL_2027)
    )
    # COMP 401 only needs MATH 101, which is in the plan anyway; COMP 400 would add PHYS 101.
    assert "COMP 401" in _planned(plan)
    assert "PHYS 101" not in _planned(plan)


# ------------------------------------------------------------------ suggestions (step 6)


def _items(plan: Plan) -> list[PlannedItem]:
    return [i for s in plan.semesters for i in s.items]


def test_gen_ed_placeholders_suggest_takeable_double_dippers() -> None:
    courses = [
        make_course("COMP 110"),
        make_course("ARTH 101", gen_eds=["FC-AESTH"]),
        make_course("ARTH 102", gen_eds=["FC-AESTH", "FC-POWER"]),
        make_course("MUSC 101", gen_eds=["FC-AESTH"], prereq=CourseReq("MUSC 100")),
    ]
    gen_ed = Program(
        "GE",
        "Gen Ed",
        ProgramKind.GEN_ED,
        "2025-2026",
        (
            Requirement(
                "aesth", "Aesthetic", RequirementKind.CHOOSE, CourseMatcher(attribute="FC-AESTH"), 1
            ),
            Requirement(
                "power", "Power", RequirementKind.CHOOSE, CourseMatcher(attribute="FC-POWER"), 1
            ),
        ),
    )
    major = Program(
        "P",
        "P",
        ProgramKind.MAJOR,
        "2025-2026",
        (
            Requirement(
                "core", "Core", RequirementKind.ALL, CourseMatcher(courses=frozenset({"COMP 110"}))
            ),
        ),
    )
    planner = DegreePlanner(Catalog(courses, []), {"P": major, "GE": gen_ed}, "GE")
    plan = planner.generate(StudentProfile(("P",), 4, FALL_2027))
    aesth = next(i for i in _items(plan) if i.requirement == "GE:aesth")
    ids = [o.course_id for o in aesth.options]
    assert ids[0] == "ARTH 102"  # covers Power too
    assert aesth.options[0].also_counts == ("Power",)
    assert "ARTH 101" in ids
    assert "MUSC 101" not in ids  # its prerequisite isn't done or planned


def test_swappable_electives_offer_same_size_alternatives() -> None:
    courses = [
        make_course("COMP 410"),
        make_course("COMP 420"),
        make_course("COMP 430", 4),
        make_course("COMP 440"),
    ]
    elective = Requirement(
        "el",
        "Elective",
        RequirementKind.CHOOSE,
        CourseMatcher(subject="COMP", min_level=400),
        count=1,
    )
    plan = _one_program_planner(courses, elective).generate(StudentProfile(("P",), 4, FALL_2027))
    picked = next(i for i in _items(plan) if i.course_id)
    assert picked.flexible and picked.requirement == "P:el"
    alternatives = {o.course_id for o in picked.options}
    assert alternatives == {"COMP 410", "COMP 420", "COMP 440"} - {picked.course_id}


def test_free_elective_ideas_fit_the_gap() -> None:
    courses = [make_course("COMP 110"), make_course("COMP 101", 1), make_course("COMP 102")]
    core = Requirement(
        "core", "Core", RequirementKind.ALL, CourseMatcher(courses=frozenset({"COMP 110"}))
    )
    profile = StudentProfile(("P",), 4, FALL_2027, credits_earned=115)  # 115 + 3 -> 2 to go
    plan = _one_program_planner(courses, core).generate(profile)
    filler = next(i for i in _items(plan) if i.label.startswith("Free elective"))
    assert filler.credits == 2
    assert [o.course_id for o in filler.options] == ["COMP 101"]


def test_cost_counts_only_the_cheapest_way_to_qualify() -> None:
    # COMP 455 needs "COMP 210 or COMP 410"; with COMP 210 done it needs nothing more.
    # COMP 447 still needs PHYS 118. Counting every ancestor made them look equal.
    courses = [
        make_course("COMP 210"),
        make_course("COMP 410"),
        make_course("PHYS 118"),
        make_course("COMP 447", prereq=CourseReq("PHYS 118")),
        make_course("COMP 455", prereq=AnyOf((CourseReq("COMP 210"), CourseReq("COMP 410")))),
    ]
    elective = Requirement(
        "el",
        "Elective",
        RequirementKind.CHOOSE,
        CourseMatcher(courses=frozenset({"COMP 447", "COMP 455"})),
        count=1,
    )
    profile = StudentProfile(
        ("P",), 3, FALL_2027, completed=(CompletedCourse("COMP 210", Grade.A),)
    )
    plan = _one_program_planner(courses, elective).generate(profile)
    assert "COMP 455" in _planned(plan)
    assert "PHYS 118" not in _planned(plan)


def test_ideas_only_offered_courses_when_the_term_has_sections() -> None:
    courses = [
        make_course("COMP 110"),
        make_course("ARTH 101", gen_eds=["FC-AESTH"]),
        make_course("ARTS 101", gen_eds=["FC-AESTH"]),
    ]
    spring = Term(Season.SPRING, 2028)
    sections = [Section("ARTS 101", "001", spring, "")]  # only ARTS 101 runs that spring
    gen_ed = Program(
        "GE",
        "Gen Ed",
        ProgramKind.GEN_ED,
        "2025-2026",
        (
            Requirement(
                "aesth", "Aesthetic", RequirementKind.CHOOSE, CourseMatcher(attribute="FC-AESTH"), 1
            ),
        ),
    )
    major = Program(
        "P",
        "P",
        ProgramKind.MAJOR,
        "2025-2026",
        (
            Requirement(
                "core", "Core", RequirementKind.ALL, CourseMatcher(courses=frozenset({"COMP 110"}))
            ),
        ),
    )
    planner = DegreePlanner(Catalog(courses, sections), {"P": major, "GE": gen_ed}, "GE")
    plan = planner.generate(StudentProfile(("P",), 4, spring))
    aesth = next(i for i in _items(plan) if i.requirement == "GE:aesth")
    assert [o.course_id for o in aesth.options] == ["ARTS 101"]
