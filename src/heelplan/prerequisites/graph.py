"""The course dependency graph.

An edge ``A -> B`` means "A may be needed before B": A appears somewhere in B's
prerequisite tree. The graph deliberately ignores AND/OR (that's the expression
tree's job). It answers structural questions:

- In what order could these courses be taken?  (topological sort)
- Is the data broken?                           (cycle detection)
- What is blocked if I delay A?                 (descendants)
- Which courses start the longest chains?       (chain heights, used by the planner)
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from collections.abc import Iterable

from heelplan.catalog.models import Course
from heelplan.prerequisites.expressions import referenced_courses


class CycleError(ValueError):
    def __init__(self, cycle: list[str]) -> None:
        self.cycle = cycle
        super().__init__("Prerequisite cycle: " + " -> ".join(cycle))


class DependencyGraph:
    def __init__(self) -> None:
        self._nodes: set[str] = set()
        self._successors: dict[str, set[str]] = defaultdict(set)
        self._predecessors: dict[str, set[str]] = defaultdict(set)

    @classmethod
    def from_courses(
        cls, courses: Iterable[Course], restrict_to: set[str] | None = None
    ) -> DependencyGraph:
        """Build edges from each course's prerequisites.

        Corequisites are not edges: they may be taken in the same semester, so
        they impose no ordering.

        ``restrict_to`` keeps only the listed nodes. The planner uses it to look
        at just the courses it still has to schedule.
        """
        graph = cls()
        for course in courses:
            if restrict_to is not None and course.course_id not in restrict_to:
                continue
            graph.add_node(course.course_id)
            if course.prerequisites is not None:
                for before in referenced_courses(course.prerequisites):
                    if restrict_to is None or before in restrict_to:
                        graph.add_edge(before, course.course_id)
        return graph

    def add_node(self, node: str) -> None:
        self._nodes.add(node)

    def add_edge(self, before: str, after: str) -> None:
        self._nodes.update((before, after))
        self._successors[before].add(after)
        self._predecessors[after].add(before)

    @property
    def nodes(self) -> frozenset[str]:
        return frozenset(self._nodes)

    def __contains__(self, node: object) -> bool:
        return node in self._nodes  # O(1), unlike ``node in graph.nodes`` (copies the set)

    def successors(self, node: str) -> frozenset[str]:
        return frozenset(self._successors.get(node, ()))

    def predecessors(self, node: str) -> frozenset[str]:
        return frozenset(self._predecessors.get(node, ()))

    def topological_order(self) -> list[str]:
        """Kahn's algorithm. A min-heap makes the order deterministic (alphabetical ties).

        Raises :class:`CycleError` if the graph has a cycle, because then no valid
        order exists.
        """
        in_degree = {node: len(self._predecessors.get(node, ())) for node in self._nodes}
        ready = [node for node, degree in in_degree.items() if degree == 0]
        heapq.heapify(ready)
        order: list[str] = []
        while ready:
            node = heapq.heappop(ready)
            order.append(node)
            for nxt in self._successors.get(node, ()):
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    heapq.heappush(ready, nxt)
        if len(order) != len(self._nodes):
            cycle = self.find_cycle()
            raise CycleError(cycle or sorted(self._nodes - set(order)))
        return order

    def find_cycle(self) -> list[str] | None:
        """Depth-first search with three colors; returns one cycle as a path, or None."""
        white, gray, black = 0, 1, 2
        color = dict.fromkeys(self._nodes, white)
        stack_path: list[str] = []

        def visit(node: str) -> list[str] | None:
            color[node] = gray
            stack_path.append(node)
            for nxt in sorted(self._successors.get(node, ())):
                if color[nxt] == gray:  # back edge: nxt is on the current path
                    return stack_path[stack_path.index(nxt) :] + [nxt]
                if color[nxt] == white and (found := visit(nxt)) is not None:
                    return found
            stack_path.pop()
            color[node] = black
            return None

        for node in sorted(self._nodes):
            if color[node] == white and (found := visit(node)) is not None:
                return found
        return None

    def ancestors(self, node: str) -> set[str]:
        """Everything that might need to come before ``node`` (transitively)."""
        return self._reach(node, self._predecessors)

    def descendants(self, node: str) -> set[str]:
        """Everything that delaying ``node`` could push back (transitively)."""
        return self._reach(node, self._successors)

    @staticmethod
    def _reach(start: str, edges: dict[str, set[str]]) -> set[str]:
        seen: set[str] = set()
        frontier = list(edges.get(start, ()))
        while frontier:
            node = frontier.pop()
            if node not in seen:
                seen.add(node)
                frontier.extend(edges.get(node, ()))
        return seen

    def longest_distances_from(self, start: str) -> dict[str, int]:
        """For every descendant of ``start``: the most edges on any path from ``start``.

        That number is the minimum count of semesters that course must come after
        ``start``: with ``A -> B -> C`` and ``A -> C``, C is at distance 2, because the
        longer route through B is the one that constrains it.

        Longest paths are NP-hard in general graphs, but easy in a DAG: process
        nodes in topological order and relax each edge once (dynamic programming).
        """
        if start not in self._nodes:
            return {}
        reachable = self.descendants(start)
        distance: dict[str, int] = {start: 0}
        for node in self.topological_order():
            if node not in distance:
                continue  # not reachable from start (or start comes later in the order)
            for nxt in self._successors.get(node, ()):
                if nxt in reachable:
                    distance[nxt] = max(distance.get(nxt, 0), distance[node] + 1)
        del distance[start]
        return distance

    def chain_heights(self) -> dict[str, int]:
        """Length of the longest chain of courses that *follow* each node.

        A course with height 3 has three more semesters of courses stacked behind
        it, so it should be taken early. This is the "critical path" idea from
        project scheduling.
        """
        heights: dict[str, int] = {}
        for node in reversed(self.topological_order()):
            following = self._successors.get(node, ())
            heights[node] = 1 + max((heights[n] for n in following), default=-1)
        return heights
