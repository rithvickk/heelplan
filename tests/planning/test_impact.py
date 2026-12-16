import pytest

from heelplan.catalog.catalog import Catalog, UnknownCourseError
from heelplan.catalog.models import Course
from heelplan.common import Grade, Season, Term
from heelplan.planning.impact import blocked_by, delay_in_plan
from heelplan.prerequisites.graph import DependencyGraph

F27, S28, F28, S29, F29 = (
    Term(Season.FALL, 2027),
    Term(Season.SPRING, 2028),
    Term(Season.FALL, 2028),
    Term(Season.SPRING, 2029),
    Term(Season.FALL, 2029),
)


@pytest.fixture
def graph(courses: list[Course]) -> DependencyGraph:
    return DependencyGraph.from_courses(courses)


def _moves(result) -> dict[str, tuple[Term, Term]]:  # type: ignore[no-untyped-def]
    return {s.course_id: (s.from_term, s.to_term) for s in result.shifts}


# ----------------------------------------------------------------------- blocked_by


def test_blocked_by_uses_longest_chain(graph: DependencyGraph) -> None:
    blocked = {b.course_id: b for b in blocked_by(graph, "COMP 210")}
    # COMP 301 needs 210 directly *and* via 211, so it's at least two terms after 210.
    assert blocked["COMP 211"].semesters_after == 1
    assert blocked["COMP 301"].semesters_after == 2
    assert blocked["COMP 301"].direct
    assert blocked["COMP 421"].semesters_after == 3
    assert not blocked["COMP 421"].direct


def test_blocked_by_end_of_chain_is_empty(graph: DependencyGraph) -> None:
    assert blocked_by(graph, "COMP 421") == []


def test_blocked_by_is_sorted_nearest_first(graph: DependencyGraph) -> None:
    distances = [b.semesters_after for b in blocked_by(graph, "COMP 110")]
    assert distances == sorted(distances)


# ------------------------------------------------------------------- delay_in_plan


def test_delay_cascades_down_the_chain(catalog: Catalog, graph: DependencyGraph) -> None:
    plan = [(F27, ["COMP 110"]), (S28, ["COMP 210"]), (F28, ["COMP 211"]), (S29, ["COMP 301"])]
    result = delay_in_plan(plan, "COMP 210", {}, catalog, graph)
    assert _moves(result) == {
        "COMP 210": (S28, F28),
        "COMP 211": (F28, S29),
        "COMP 301": (S29, F29),
    }
    assert result.shifts[0].course_id == "COMP 210"
    assert result.graduation_delayed


def test_delay_with_slack_moves_nothing_else(catalog: Catalog, graph: DependencyGraph) -> None:
    plan = [(F27, ["COMP 110"]), (S28, ["COMP 210"]), (S29, ["COMP 211"])]
    result = delay_in_plan(plan, "COMP 210", {}, catalog, graph)
    assert _moves(result) == {"COMP 210": (S28, F28)}
    assert not result.graduation_delayed


def test_delay_waits_for_offered_season(catalog: Catalog, graph: DependencyGraph) -> None:
    # COMP 426 is fall-only: when COMP 301 slips from spring to fall, 426 can't follow
    # in the next spring and has to wait a whole year.
    plan = [(S28, ["COMP 210"]), (F28, ["COMP 211"]), (S29, ["COMP 301"]), (F29, ["COMP 426"])]
    result = delay_in_plan(plan, "COMP 301", {"COMP 110": Grade.A}, catalog, graph)
    assert _moves(result)["COMP 426"] == (F29, Term(Season.FALL, 2030))


def test_delay_drags_corequisite_along(catalog: Catalog, graph: DependencyGraph) -> None:
    plan = [(F27, ["MATH 231"]), (S28, ["PHYS 118", "PHYS 118L"])]
    result = delay_in_plan(plan, "PHYS 118", {}, catalog, graph)
    assert _moves(result) == {"PHYS 118": (S28, F28), "PHYS 118L": (S28, F28)}


def test_delay_leaves_already_broken_courses_alone(
    catalog: Catalog, graph: DependencyGraph
) -> None:
    # COMP 301 is already missing COMP 211; delaying 210 must not push it forever.
    plan = [(F27, ["COMP 110"]), (S28, ["COMP 210"]), (F28, ["COMP 301"])]
    result = delay_in_plan(plan, "COMP 210", {}, catalog, graph)
    assert _moves(result) == {"COMP 210": (S28, F28)}


def test_delay_course_not_in_plan_raises(catalog: Catalog, graph: DependencyGraph) -> None:
    with pytest.raises(ValueError, match="isn't in this plan"):
        delay_in_plan([(F27, ["COMP 110"])], "COMP 210", {}, catalog, graph)
    with pytest.raises(UnknownCourseError):
        delay_in_plan([(F27, ["COMP 110"])], "COMP 999", {}, catalog, graph)
