import pytest

from heelplan.catalog.models import Course
from heelplan.prerequisites.graph import CycleError, DependencyGraph


@pytest.fixture
def graph(courses: list[Course]) -> DependencyGraph:
    return DependencyGraph.from_courses(courses)


def test_topological_order_respects_every_edge(graph: DependencyGraph) -> None:
    order = graph.topological_order()
    position = {node: i for i, node in enumerate(order)}
    for node in graph.nodes:
        for after in graph.successors(node):
            assert position[node] < position[after], f"{node} must precede {after}"


def test_cycle_is_detected_and_reported() -> None:
    graph = DependencyGraph()
    graph.add_edge("A", "B")
    graph.add_edge("B", "C")
    graph.add_edge("C", "A")
    graph.add_edge("C", "D")
    with pytest.raises(CycleError) as info:
        graph.topological_order()
    cycle = info.value.cycle
    assert cycle[0] == cycle[-1] and set(cycle) == {"A", "B", "C"}


def test_descendants_show_what_delaying_a_course_blocks(graph: DependencyGraph) -> None:
    assert graph.descendants("COMP 211") == {"COMP 301", "COMP 421", "COMP 426"}


def test_ancestors_include_or_alternatives(graph: DependencyGraph) -> None:
    assert graph.ancestors("COMP 455") == {
        "COMP 110",
        "COMP 210",
        "COMP 283",
        "MATH 231",
        "MATH 232",
        "MATH 381",
    }


def test_chain_heights_measure_longest_following_chain(graph: DependencyGraph) -> None:
    heights = graph.chain_heights()
    # COMP 110 -> 210 -> 211 -> 301 -> 421: four courses follow 110
    assert heights["COMP 110"] == 4
    assert heights["COMP 421"] == 0


def test_restrict_to_drops_other_nodes(courses: list[Course]) -> None:
    graph = DependencyGraph.from_courses(courses, restrict_to={"COMP 210", "COMP 211"})
    assert graph.nodes == {"COMP 210", "COMP 211"}


def test_longest_distances_prefer_the_longer_route() -> None:
    graph = DependencyGraph()
    graph.add_edge("A", "B")
    graph.add_edge("B", "C")
    graph.add_edge("A", "C")  # shortcut edge must not shorten C's distance
    graph.add_edge("X", "A")
    assert graph.longest_distances_from("A") == {"B": 1, "C": 2}
    assert graph.longest_distances_from("C") == {}
    assert graph.longest_distances_from("missing") == {}
