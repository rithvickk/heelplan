"""Weekly schedule conflict detection.

Phase 5 builds a schedule *generator* on top of this (backtracking search over
section combinations). See docs/learning-path.md; that's one of your exercises.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations

from heelplan.catalog.models import Section


def find_conflicts(sections: Sequence[Section]) -> list[tuple[Section, Section]]:
    """Every pair of sections whose meeting times overlap.

    O(n^2) pairwise comparison. With at most ~7 classes a week that's about 21
    comparisons, so the simple approach is the right one. (Sorting by start time
    would matter for thousands of intervals, not here.)
    """
    return [(a, b) for a, b in combinations(sections, 2) if a.conflicts_with(b)]


def fits_schedule(candidate: Section, schedule: Sequence[Section]) -> bool:
    return not any(candidate.conflicts_with(existing) for existing in schedule)
