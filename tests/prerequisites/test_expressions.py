import pytest

from heelplan.common import Grade
from heelplan.prerequisites.expressions import (
    AllOf,
    AnyOf,
    CourseReq,
    courses_to_satisfy,
    describe,
    is_satisfied,
    parse_prereq,
    referenced_courses,
    to_data,
    unmet,
)

# COMP 210 (C or better) AND (MATH 231 OR MATH 241)
EXPR = AllOf(
    (CourseReq("COMP 210", Grade.C), AnyOf((CourseReq("MATH 231"), CourseReq("MATH 241"))))
)


@pytest.mark.parametrize(
    ("grades", "expected"),
    [
        ({}, False),
        ({"COMP 210": Grade.A}, False),
        ({"COMP 210": Grade.A, "MATH 241": Grade.D}, True),
        ({"COMP 210": Grade.C_MINUS, "MATH 231": Grade.A}, False),  # min grade not met
        ({"COMP 210": Grade.TRANSFER, "MATH 231": Grade.B}, True),
        ({"COMP 210": Grade.B, "MATH 231": Grade.F}, False),  # F never passes
    ],
)
def test_is_satisfied(grades: dict[str, Grade], expected: bool) -> None:
    assert is_satisfied(EXPR, grades) is expected


def test_unmet_returns_only_the_missing_part() -> None:
    remaining = unmet(EXPR, {"COMP 210": Grade.B})
    assert remaining == AnyOf((CourseReq("MATH 231"), CourseReq("MATH 241")))
    assert unmet(EXPR, {"COMP 210": Grade.B, "MATH 231": Grade.B}) is None


def test_courses_to_satisfy_picks_cheapest_or_branch() -> None:
    assert courses_to_satisfy(EXPR, {}) == {"COMP 210", "MATH 231"}  # alphabetical tie-break
    costly = {"MATH 231": 5, "MATH 241": 1}
    assert courses_to_satisfy(EXPR, {}, cost=lambda c: costly.get(c, 1)) == {"COMP 210", "MATH 241"}
    assert courses_to_satisfy(EXPR, {"MATH 241": Grade.A}) == {"COMP 210"}


def test_referenced_courses() -> None:
    assert referenced_courses(EXPR) == {"COMP 210", "MATH 231", "MATH 241"}


def test_describe_adds_parentheses_only_where_needed() -> None:
    assert describe(EXPR) == "COMP 210 (C or better) and (MATH 231 or MATH 241)"


def test_parse_round_trip() -> None:
    data = {"all": [{"course": "COMP 210", "min_grade": "C"}, {"any": ["MATH 231", "MATH 241"]}]}
    expr = parse_prereq(data)
    assert expr == EXPR
    assert parse_prereq(to_data(EXPR)) == EXPR


@pytest.mark.parametrize("bad", [{"all": []}, {"nope": 1}, 42, {"any": [None]}])
def test_parse_rejects_malformed(bad: object) -> None:
    with pytest.raises(ValueError):
        parse_prereq(bad)


def test_certainly_required_ignores_alternatives() -> None:
    from heelplan.prerequisites.expressions import AllOf, AnyOf, CourseReq, certainly_required

    expr = AllOf((CourseReq("MATH 110"), AnyOf((CourseReq("MATH 130"), CourseReq("MATH 129P")))))
    assert certainly_required(expr) == {"MATH 110"}
    both = AnyOf((AllOf((CourseReq("COMP 110"), CourseReq("MATH 231"))), CourseReq("COMP 110")))
    assert certainly_required(both) == {"COMP 110"}
