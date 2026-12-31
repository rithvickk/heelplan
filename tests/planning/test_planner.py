from dataclasses import replace

import pytest

from heelplan.catalog.catalog import Catalog
from heelplan.catalog.models import Course, Section
from heelplan.common import Grade, Season, Term
from heelplan.planning.models import (
    FREE_ELECTIVE,
    CompletedCourse,
    ConcentrationChoice,
    CoursePick,
    CoursePlacement,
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
    Concentration,
    ConcentrationGroup,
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


def test_swappable_elective_alternatives_fit_the_requirement() -> None:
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
    # "Choose one course": any of them, whatever its size (swapping re-plans the load).
    every = {"COMP 410", "COMP 420", "COMP 430", "COMP 440"} - {picked.course_id}
    assert set(picked.alternatives) == every

    # "3 credits of electives": same-size courses only, so a swap can't leave it short.
    courses.append(make_course("COMP 450", 4))
    by_credits = Requirement(
        "el",
        "Elective",
        RequirementKind.CREDITS,
        CourseMatcher(subject="COMP", min_level=400),
        credits=3,
    )
    plan = _one_program_planner(courses, by_credits).generate(StudentProfile(("P",), 4, FALL_2027))
    picked = next(i for i in _items(plan) if i.course_id)
    assert picked.credits == 4
    assert set(picked.alternatives) == {"COMP 430", "COMP 450"} - {picked.course_id}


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


# ------------------------------------------------- concentrations and course picks


def _with_groups(program: Program, *groups: ConcentrationGroup) -> Program:
    return replace(program, concentration_groups=groups)


@pytest.fixture
def conc_major(mini_major: Program) -> Program:
    """Mini CS plus a required concentration and an optional pathway."""
    placeholder = Requirement(
        "conc",
        "Two concentration courses",
        RequirementKind.CREDITS,
        CourseMatcher(text="Two courses from a concentration (see below)"),
        credits=6,
    )
    theory = Concentration(
        "theory",
        "Theory",
        requirements=(
            Requirement(
                "concentration-theory-r1",
                "Theory: algorithms",
                RequirementKind.ALL,
                CourseMatcher(courses=frozenset({"COMP 455"})),
            ),
        ),
        replaces=frozenset({"conc"}),
        focus=frozenset({"COMP 455"}),
    )
    systems = Concentration(
        "systems",
        "Systems",
        requirements=(
            Requirement(
                "concentration-systems-r1",
                "Systems: one of",
                RequirementKind.CHOOSE,
                CourseMatcher(courses=frozenset({"COMP 421", "COMP 426"})),
                count=1,
            ),
        ),
        replaces=frozenset({"conc"}),
    )
    web = Concentration("web", "Web", focus=frozenset({"COMP 426"}))
    return _with_groups(
        replace(mini_major, requirements=(*mini_major.requirements, placeholder)),
        ConcentrationGroup("concentration", "Concentration", True, (theory, systems)),
        ConcentrationGroup("pathway", "Pathway", False, (web,)),
    )


def test_with_concentrations_swaps_requirements(conc_major: Program) -> None:
    chosen = conc_major.with_concentrations({"concentration": "theory", "pathway": "web"})
    assert chosen.name == "Mini CS (Theory, Web)"
    ids = [r.id for r in chosen.requirements]
    assert "conc" not in ids and "concentration-theory-r1" in ids
    assert chosen.focus == {"COMP 455", "COMP 426"}
    assert conc_major.with_concentrations({}) is conc_major
    with pytest.raises(ValueError, match="no concentration option"):
        conc_major.with_concentrations({"concentration": "nope"})


def _planner_for(catalog: Catalog, program: Program, mini_gen_ed: Program) -> DegreePlanner:
    return DegreePlanner(catalog, {program.id: program, "GE": mini_gen_ed}, default_gen_ed_id="GE")


def test_plan_uses_the_chosen_concentration(
    catalog: Catalog, conc_major: Program, mini_gen_ed: Program
) -> None:
    planner = _planner_for(catalog, conc_major, mini_gen_ed)
    undecided = planner.generate(StudentProfile(("MINI",), 1, FALL_2027))
    assert any("choose your concentration" in w for w in undecided.warnings)
    assert any("concentration courses" in i.label for s in undecided.semesters for i in s.items)

    theory = planner.generate(
        StudentProfile(
            ("MINI",),
            1,
            FALL_2027,
            concentrations=(ConcentrationChoice("MINI", "concentration", "theory"),),
        )
    )
    assert not any("choose your concentration" in w for w in theory.warnings)
    assert "COMP 455" in _term_of(theory)
    assert theory.progress[0].program.name == "Mini CS (Theory)"
    assert not any("concentration courses" in i.label for s in theory.semesters for i in s.items)


def test_pathway_courses_are_suggested_first(
    catalog: Catalog, conc_major: Program, mini_gen_ed: Program
) -> None:
    planner = _planner_for(catalog, conc_major, mini_gen_ed)
    profile = StudentProfile(
        ("MINI",),
        1,
        FALL_2027,
        concentrations=(
            ConcentrationChoice("MINI", "concentration", "systems"),
            ConcentrationChoice("MINI", "pathway", "web"),
        ),
    )
    plan = planner.generate(profile)
    electives = [
        i.course_id for s in plan.semesters for i in s.items if i.requirement == "MINI:electives"
    ]
    assert "COMP 426" in electives


def test_picked_course_fills_its_slot_in_the_chosen_term(planner: DegreePlanner) -> None:
    spring_2030 = Term(Season.SPRING, 2030)
    plan = planner.generate(
        StudentProfile(
            ("MINI",), 1, FALL_2027, picks=(CoursePick("COMP 421", "MINI:electives", spring_2030),)
        )
    )
    when = _term_of(plan)
    assert when["COMP 421"] == spring_2030
    item = next(i for s in plan.semesters for i in s.items if i.course_id == "COMP 421")
    assert item.requirement == "MINI:electives"  # still swappable


def test_pick_for_a_gen_ed_placeholder_and_a_free_elective(
    courses: list[Course], sections: list[Section], mini_major: Program, mini_gen_ed: Program
) -> None:
    catalog = Catalog(
        [
            *courses,
            make_course("ARTH 151", gen_eds=["FC-AESTH"]),
            make_course("MUSC 121", gen_eds=["FC-AESTH"]),
            make_course("DRAM 120"),
        ],
        sections,
    )
    planner = _planner_for(catalog, mini_major, mini_gen_ed)
    before = planner.generate(StudentProfile(("MINI",), 1, FALL_2027))
    slot = next(i for s in before.semesters for i in s.items if i.requirement == "GE:aesth")
    assert slot.kind is ItemKind.PLACEHOLDER
    assert set(slot.alternatives) == {"ARTH 151", "MUSC 121"}

    after = planner.generate(
        StudentProfile(
            ("MINI",),
            1,
            FALL_2027,
            picks=(
                CoursePick("MUSC 121", "GE:aesth", Term(Season.SPRING, 2028)),
                CoursePick("DRAM 120", None, Term(Season.FALL, 2028)),
            ),
        )
    )
    when = _term_of(after)
    assert when["MUSC 121"] == Term(Season.SPRING, 2028)
    assert when["DRAM 120"] == Term(Season.FALL, 2028)
    assert not any(
        i.requirement == "GE:aesth" and i.kind is ItemKind.PLACEHOLDER
        for s in after.semesters
        for i in s.items
    )
    free = next(i for s in after.semesters for i in s.items if i.course_id == "DRAM 120")
    assert free.requirement == FREE_ELECTIVE
    assert after.projected_total_credits == before.projected_total_credits  # it replaced a filler


def test_picks_that_cannot_count_are_reported(planner: DegreePlanner) -> None:
    plan = planner.generate(
        StudentProfile(
            ("MINI",),
            1,
            FALL_2027,
            completed=(CompletedCourse("COMP 110", Grade.A),),
            picks=(
                CoursePick("MATH 231", "MINI:electives"),  # not a COMP 400+ course
                CoursePick("XYZ 999", "MINI:electives"),
            ),
        )
    )
    assert any("MATH 231 doesn't count toward 'Upper electives'" in w for w in plan.warnings)
    assert any("XYZ 999, which isn't in the catalog" in w for w in plan.warnings)


def test_pick_too_early_for_its_prerequisites_moves_later_with_a_warning(
    planner: DegreePlanner,
) -> None:
    plan = planner.generate(
        StudentProfile(
            ("MINI",), 1, FALL_2027, picks=(CoursePick("COMP 421", "MINI:electives", FALL_2027),)
        )
    )
    assert _term_of(plan)["COMP 421"] > FALL_2027  # needs COMP 301 first
    assert any("You asked for COMP 421 in Fall 2027" in w for w in plan.warnings)


def test_a_pathway_that_can_fill_a_requirement_is_the_only_choice(
    catalog: Catalog, mini_major: Program, mini_gen_ed: Program
) -> None:
    def plan_for(focus: frozenset[str]) -> list[PlannedItem]:
        pathway = Concentration("p", "Pathway", focus=focus)
        program = _with_groups(
            mini_major, ConcentrationGroup("pathway", "Pathway", False, (pathway,))
        )
        profile = StudentProfile(
            ("MINI",), 1, FALL_2027, concentrations=(ConcentrationChoice("MINI", "pathway", "p"),)
        )
        plan = _planner_for(catalog, program, mini_gen_ed).generate(profile)
        return [i for s in plan.semesters for i in s.items if i.requirement == "MINI:electives"]

    # Two pathway courses cover "two upper electives": nothing else is offered.
    narrowed = plan_for(frozenset({"COMP 421", "COMP 426"}))
    assert {i.course_id for i in narrowed} == {"COMP 421", "COMP 426"}
    for item in narrowed:
        assert set(item.alternatives) <= {"COMP 421", "COMP 426"}

    # One pathway course can't cover two: it goes first, the rest stay open.
    partial = plan_for(frozenset({"COMP 426"}))
    assert "COMP 426" in {i.course_id for i in partial}
    assert len({i.course_id for i in partial}) == 2


def test_dropdowns_also_offer_courses_that_need_prerequisites_first(
    courses: list[Course], sections: list[Section], mini_major: Program, mini_gen_ed: Program
) -> None:
    catalog = Catalog(
        [
            *courses,
            make_course("ARTH 151", gen_eds=["FC-AESTH"]),
            make_course("ARTH 351", gen_eds=["FC-AESTH"], prereq=CourseReq("ARTH 151")),
        ],
        sections,
    )
    plan = _planner_for(catalog, mini_major, mini_gen_ed).generate(
        StudentProfile(("MINI",), 1, FALL_2027)
    )
    slot = next(i for s in plan.semesters for i in s.items if i.requirement == "GE:aesth")
    assert slot.alternatives == ("ARTH 151", "ARTH 351")  # ready first
    assert [o.course_id for o in slot.options] == ["ARTH 151"]  # ideas: ready only

    # Picking it adds the prerequisite.
    picked = _planner_for(catalog, mini_major, mini_gen_ed).generate(
        StudentProfile(("MINI",), 1, FALL_2027, picks=(CoursePick("ARTH 351", "GE:aesth"),))
    )
    when = _term_of(picked)
    assert when["ARTH 151"] < when["ARTH 351"]


def test_a_listed_prerequisite_counts_toward_the_requirement() -> None:
    from heelplan.planning.planner import _prerequisites_first

    basic = make_course("MATH 521")
    advanced = make_course("MATH 522", prereq=CourseReq("MATH 521"))
    other = make_course("MATH 578")
    order = _prerequisites_first([advanced, other, basic], [advanced, other, basic], set())
    assert [c.course_id for c in order] == ["MATH 521", "MATH 522", "MATH 578"]
    # Already taken: nothing moves.
    order = _prerequisites_first([advanced, other], [advanced, other], {"MATH 521"})
    assert [c.course_id for c in order] == ["MATH 522", "MATH 578"]


def test_moving_a_required_course_keeps_what_it_counts_for(planner: DegreePlanner) -> None:
    base = planner.generate(StudentProfile(("MINI",), 1, FALL_2027))
    before = _term_of(base)["COMP 211"]
    later = Term(Season.SPRING, 2030)
    assert later > before
    moved = planner.generate(
        StudentProfile(("MINI",), 1, FALL_2027, placements=(CoursePlacement("COMP 211", later),))
    )
    assert _term_of(moved)["COMP 211"] == later
    item = next(i for s in moved.semesters for i in s.items if i.course_id == "COMP 211")
    original = next(i for s in base.semesters for i in s.items if i.course_id == "COMP 211")
    assert (item.requirement, item.reasons) == (original.requirement, original.reasons)

    gone = planner.generate(
        StudentProfile(("MINI",), 1, FALL_2027, placements=(CoursePlacement("ART 101", later),))
    )
    assert any("ART 101 is no longer in your plan" in w for w in gone.warnings)


# ------------------------------------------------- progression: order and pacing


def _all_of(*course_ids: str, name: str = "Core") -> Requirement:
    return Requirement(
        name.lower().replace(" ", "-")[:20],
        name,
        RequirementKind.ALL,
        CourseMatcher(courses=frozenset(course_ids)),
    )


def test_lab_goes_with_its_lecture_never_before_it() -> None:
    lecture = make_course("CHEM 101")
    lab = make_course("CHEM 101L", 1, concurrent=CourseReq("CHEM 101"))
    plan = _one_program_planner([lecture, lab], _all_of("CHEM 101L")).generate(
        StudentProfile(("P",), 1, FALL_2027)
    )
    terms = _term_of(plan)
    assert terms["CHEM 101"] == terms["CHEM 101L"] == FALL_2027  # added and paired


def test_pre_or_corequisite_comes_first_or_together() -> None:
    courses = [
        make_course("MATH 231"),
        make_course("MATH 383", prereq=CourseReq("MATH 231")),
        make_course("PHYS 331", concurrent=CourseReq("MATH 383")),
    ]
    plan = _one_program_planner(courses, _all_of("PHYS 331")).generate(
        StudentProfile(("P",), 2, FALL_2027)
    )
    terms = _term_of(plan)
    assert terms["MATH 383"] <= terms["PHYS 331"]
    assert terms["MATH 231"] < terms["MATH 383"]


def test_placement_counts_only_as_a_prerequisite() -> None:
    courses = [make_course("MATH 130"), make_course("MATH 231", 4, prereq=CourseReq("MATH 130"))]
    planner = _one_program_planner(courses, _all_of("MATH 231"))
    placed = planner.generate(
        StudentProfile(("P",), 1, FALL_2027, placed_out=frozenset({"MATH 130"}))
    )
    assert "MATH 130" not in _planned(placed)
    assert _term_of(placed)["MATH 231"] == FALL_2027
    assert placed.credits_earned == 0  # placement earns no credit
    unplaced = planner.generate(StudentProfile(("P",), 1, FALL_2027))
    assert _term_of(unplaced)["MATH 130"] < _term_of(unplaced)["MATH 231"]


def test_advanced_courses_wait_for_class_standing() -> None:
    courses = [make_course("HIST 101"), make_course("HIST 398"), make_course("HIST 590")]
    plan = _one_program_planner(courses, _all_of("HIST 101", "HIST 398", "HIST 590")).generate(
        StudentProfile(("P",), 1, FALL_2027)
    )
    terms = _term_of(plan)
    assert terms["HIST 101"] == FALL_2027
    assert terms["HIST 398"] >= Term(Season.FALL, 2028)  # sophomore year
    assert terms["HIST 590"] >= Term(Season.SPRING, 2030)  # second half of junior year


def test_pacing_never_delays_graduation() -> None:
    courses = [make_course("HIST 590"), make_course("HIST 591")]
    plan = _one_program_planner(courses, _all_of("HIST 590", "HIST 591")).generate(
        StudentProfile(("P",), 4, FALL_2027)  # a senior with two semesters left
    )
    terms = _term_of(plan)
    assert set(terms) == {"HIST 590", "HIST 591"}
    assert max(terms.values()) <= Term(Season.SPRING, 2028)


def test_first_year_foundations_come_before_gateway_courses() -> None:
    # Five major courses that each unlock another would fill the first fall on their own.
    courses = [make_course("ENGL 105")]
    for n in range(1, 6):
        courses += [
            make_course(f"AAA 10{n}"),
            make_course(f"AAA 20{n}", prereq=CourseReq(f"AAA 10{n}")),
        ]
    major = Program(
        "P",
        "P",
        ProgramKind.MAJOR,
        "2025-2026",
        (_all_of(*(c.course_id for c in courses if c.subject == "AAA")),),
    )
    gen_ed = Program(
        "GE",
        "Gen Ed",
        ProgramKind.GEN_ED,
        "2025-2026",
        (_all_of("ENGL 105", name="First-Year Foundations: Writing"),),
    )
    planner = DegreePlanner(Catalog(courses, []), {"P": major, "GE": gen_ed}, "GE")
    terms = _term_of(planner.generate(StudentProfile(("P",), 1, FALL_2027)))
    assert terms["ENGL 105"] == FALL_2027


def test_passed_courses_imply_what_they_required() -> None:
    # Passed Calculus I, so past algebra: CHEM 101's "MATH 110" doesn't add MATH 110.
    courses = [
        make_course("MATH 110"),
        make_course("MATH 130", prereq=CourseReq("MATH 110")),
        make_course("MATH 231", 4, prereq=CourseReq("MATH 130")),
        make_course("CHEM 101", prereq=CourseReq("MATH 110")),
    ]
    plan = _one_program_planner(courses, _all_of("CHEM 101")).generate(
        StudentProfile(("P",), 1, FALL_2027, completed=(CompletedCourse("MATH 231", "B"),))
    )
    assert _planned(plan) == {"CHEM 101"}
    assert _term_of(plan)["CHEM 101"] == FALL_2027


# ------------------------------------------- swaps: prerequisites and plan length


def test_an_either_or_prerequisite_prefers_the_undergraduate_course() -> None:
    courses = [
        make_course("BIOS 650"),
        make_course("STOR 435"),
        make_course("COMP 562", prereq=AnyOf((CourseReq("BIOS 650"), CourseReq("STOR 435")))),
    ]
    plan = _one_program_planner(courses, _all_of("COMP 562")).generate(
        StudentProfile(("P",), 2, FALL_2027)
    )
    assert _planned(plan) == {"STOR 435", "COMP 562"}


def test_prerequisite_cost_counts_the_whole_chain() -> None:
    # COMP 430 needs MATH 202, which needs MATH 101: two more courses. COMP 420 needs one.
    courses = [
        make_course("MATH 101"),
        make_course("MATH 202", prereq=CourseReq("MATH 101")),
        make_course("PHYS 101"),
        make_course("COMP 430", prereq=CourseReq("MATH 202")),
        make_course("COMP 420", prereq=CourseReq("PHYS 101")),
    ]
    elective = Requirement(
        "el", "Elective", RequirementKind.CHOOSE, CourseMatcher(subject="COMP"), count=1
    )
    plan = _one_program_planner(courses, elective).generate(StudentProfile(("P",), 2, FALL_2027))
    assert _planned(plan) == {"PHYS 101", "COMP 420"}
    picked = next(i for i in _items(plan) if i.course_id == "COMP 420")
    # The swap menu says what the other choice would add.
    assert picked.alternatives == ("COMP 430",)
    assert picked.alternative_needs == {"COMP 430": ("MATH 101", "MATH 202")}


def test_ready_swaps_are_listed_before_ones_that_add_courses() -> None:
    courses = [
        make_course("MATH 101"),
        make_course("COMP 410"),
        make_course("COMP 420", prereq=CourseReq("MATH 101")),
        make_course("COMP 430"),
    ]
    elective = Requirement(
        "el", "Elective", RequirementKind.CHOOSE, CourseMatcher(subject="COMP"), count=1
    )
    plan = _one_program_planner(courses, elective).generate(StudentProfile(("P",), 2, FALL_2027))
    picked = next(i for i in _items(plan) if i.course_id)
    assert picked.course_id in {"COMP 410", "COMP 430"}
    assert picked.alternatives[-1] == "COMP 420"
    assert picked.alternative_needs.get("COMP 420") == ("MATH 101",)
    assert all(c not in picked.alternative_needs for c in picked.alternatives[:-1])


def test_one_subject_cap_never_adds_a_semester() -> None:
    # A senior with two semesters left and ten business courses: the per-subject limit
    # (spreading a subject out) would need a third semester, so the plan ignores it.
    courses = [make_course(f"BUSI 4{n:02d}") for n in range(10)]
    done = [make_course(f"HIST {n}") for n in range(101, 131)]  # 90 credits so far
    planner = _one_program_planner([*courses, *done], _all_of(*(c.course_id for c in courses)))
    plan = planner.generate(
        StudentProfile(
            ("P",), 4, FALL_2027, completed=tuple(CompletedCourse(c.course_id, "B") for c in done)
        )
    )
    terms = _term_of(plan)
    assert len(terms) == 10
    assert max(terms.values()) <= Term(Season.SPRING, 2028)
