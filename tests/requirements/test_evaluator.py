import pytest

from heelplan.catalog.catalog import Catalog
from heelplan.requirements.evaluator import evaluate_program, requirement_key
from heelplan.requirements.models import (
    CourseMatcher,
    Program,
    ProgramKind,
    Requirement,
    RequirementKind,
)
from tests.conftest import make_course


def _by_id(progress):  # type: ignore[no-untyped-def]
    return {rp.requirement.id: rp for rp in progress.requirements}


def test_nothing_completed_means_nothing_satisfied(catalog: Catalog, mini_major: Program) -> None:
    progress = evaluate_program(mini_major, [], catalog)
    assert not progress.satisfied
    reqs = _by_id(progress)
    assert reqs["core"].missing_courses == ("COMP 110", "COMP 210", "COMP 211")
    assert reqs["electives"].remaining_count == 2


def test_all_requirement_tracks_missing_courses(catalog: Catalog, mini_major: Program) -> None:
    reqs = _by_id(evaluate_program(mini_major, ["COMP 110", "COMP 211"], catalog))
    assert reqs["core"].applied == ("COMP 110", "COMP 211")
    assert reqs["core"].missing_courses == ("COMP 210",)


def test_course_counts_once_within_a_program(catalog: Catalog, mini_major: Program) -> None:
    # COMP 455 and 421 are electives; core courses must not also count as electives.
    passed = ["COMP 110", "COMP 210", "COMP 211", "COMP 283", "COMP 421", "COMP 455"]
    progress = evaluate_program(mini_major, passed, catalog)
    reqs = _by_id(progress)
    assert set(reqs["electives"].applied) == {"COMP 421", "COMP 455"}
    assert progress.satisfied
    all_applied = [c for rp in progress.requirements for c in rp.applied]
    assert len(all_applied) == len(set(all_applied))


def test_attribute_requirement(catalog: Catalog, mini_gen_ed: Program) -> None:
    reqs = _by_id(evaluate_program(mini_gen_ed, ["MATH 231"], catalog))
    assert reqs["quant"].satisfied
    assert not reqs["aesth"].satisfied


def test_self_reported_requirement_counts_as_done(catalog: Catalog, mini_gen_ed: Program) -> None:
    reqs = _by_id(evaluate_program(mini_gen_ed, [], catalog, {requirement_key("GE", "aesth")}))
    assert reqs["aesth"].satisfied and reqs["aesth"].self_reported
    assert reqs["aesth"].applied == ()
    assert not reqs["quant"].satisfied  # only the one the student marked


def test_overlapping_requirement_may_reuse_a_course(catalog: Catalog) -> None:
    def program(overlaps: bool) -> Program:
        return Program(
            "P",
            "P",
            ProgramKind.GEN_ED,
            "2026-2027",
            (
                Requirement("quant", "Quant", RequirementKind.CHOOSE, QUANT, count=1),
                Requirement(
                    "again", "Again", RequirementKind.CHOOSE, QUANT, count=1, overlaps=overlaps
                ),
            ),
        )

    assert not _by_id(evaluate_program(program(False), ["MATH 231"], catalog))["again"].satisfied
    assert _by_id(evaluate_program(program(True), ["MATH 231"], catalog))["again"].satisfied


QUANT = CourseMatcher(attribute="FC-QUANT")


@pytest.mark.parametrize(
    ("pattern", "gen_eds", "expected"),
    [
        ("FC-QUANT", {"FC-QUANT"}, True),
        ("FY-SEMINAR|FY-LAUNCH", {"FY-LAUNCH"}, True),
        ("HI-*", {"HI-INTERN"}, True),
        ("HI-*", {"FC-QUANT"}, False),
        ("FY-SEMINAR|FY-LAUNCH", {"FY-DATA"}, False),
    ],
)
def test_attribute_alternatives_and_wildcards(
    pattern: str, gen_eds: set[str], expected: bool
) -> None:
    course = make_course("TEST 101", gen_eds=gen_eds)
    assert CourseMatcher(attribute=pattern).matches(course) is expected


def test_not_subjects_matches_courses_outside_a_school() -> None:
    outside = CourseMatcher(not_subjects=frozenset({"busi"}))
    assert outside.matches(make_course("COMP 210"))
    assert not outside.matches(make_course("BUSI 401"))
    assert outside.is_rule_based
    assert "outside BUSI" in outside.describe()
