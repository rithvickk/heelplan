"""Generate conflict-free weekly schedules for one term, ranked by preferences.

The search is classic **backtracking**:

    search(i, chosen):
        if every slot is filled: record chosen
        for section in candidates for slot i:
            if section fits with everything already chosen:
                search(i + 1, chosen + [section])

A *slot* is one (course, component) pair. A course with a lecture and a lab needs
one section of each, so it contributes two slots.

Two details make it fast in practice:

1. **Fewest options first.** Slots with the fewest candidate sections are filled
   first (the "most constrained variable" heuristic from constraint solving). A
   dead end is then found near the top of the search tree, where pruning it cuts
   away the most work.
2. **A node budget.** The number of combinations grows multiplicatively with
   every course, so the search stops after ``max_nodes`` steps and reports that it
   was truncated, rather than hanging on a pathological input.

Ranking is a weighted penalty (lower is better). Every penalty comes with a
human-readable note, so the UI can explain *why* one schedule beats another.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import time

from heelplan.catalog.models import Section, SectionComponent, Weekday
from heelplan.common import normalize_course_id
from heelplan.scheduling.conflicts import fits_schedule

# Penalty weights. Tune these by asking students which schedule they'd pick.
EARLY_CLASS_PENALTY = 3  # per meeting day that starts before the preferred time
FREE_DAY_PENALTY = 5  # per meeting on a day the student wants free
GAP_PENALTY_PER_HOUR = 1  # per hour of idle time between classes on the same day
FULL_SECTION_PENALTY = 4  # per section that has no open seat right now
PREFERRED_INSTRUCTOR_BONUS = 2  # subtracted per section with a preferred instructor

DEFAULT_MAX_NODES = 50_000


@dataclass(frozen=True)
class Preferences:
    earliest_start: time | None = None  # e.g. 10:00 = "no classes before 10"
    free_days: frozenset[Weekday] = frozenset()
    preferred_instructors: frozenset[str] = frozenset()
    minimize_gaps: bool = True


@dataclass(frozen=True)
class RankedSchedule:
    sections: tuple[Section, ...]
    penalty: int
    notes: tuple[str, ...]


@dataclass(frozen=True)
class ScheduleSearchResult:
    schedules: tuple[RankedSchedule, ...]  # best first
    missing: tuple[str, ...]  # requested courses with no sections this term
    combinations_found: int
    truncated: bool  # True if the node budget ran out before the search finished


@dataclass
class _Search:
    slots: list[list[Section]]
    preferences: Preferences
    full_section_ids: frozenset[str]
    limit: int
    max_nodes: int
    nodes: int = 0
    found: int = 0
    truncated: bool = False
    # Max-heap of the best `limit` schedules, via negated penalties. The counter
    # breaks ties so heapq never has to compare tuples of Sections.
    best: list[tuple[int, int, RankedSchedule]] = field(default_factory=list)

    def run(self, index: int, chosen: list[Section]) -> None:
        if self.truncated:
            return
        self.nodes += 1
        if self.nodes > self.max_nodes:
            self.truncated = True
            return
        if index == len(self.slots):
            self._record(chosen)
            return
        for section in self.slots[index]:
            if fits_schedule(section, chosen):
                chosen.append(section)
                self.run(index + 1, chosen)
                chosen.pop()

    def _record(self, chosen: list[Section]) -> None:
        self.found += 1
        penalty, notes = score(chosen, self.preferences, self.full_section_ids)
        ordered = tuple(sorted(chosen, key=lambda s: (s.course_id, s.component.value)))
        entry = (-penalty, -self.found, RankedSchedule(ordered, penalty, notes))
        if len(self.best) < self.limit:
            heapq.heappush(self.best, entry)
        elif entry > self.best[0]:  # better (lower penalty) than the worst kept one
            heapq.heapreplace(self.best, entry)


def generate_schedules(
    course_ids: Iterable[str],
    sections: Iterable[Section],
    preferences: Preferences | None = None,
    *,
    full_section_ids: Iterable[str] = (),
    limit: int = 5,
    max_nodes: int = DEFAULT_MAX_NODES,
) -> ScheduleSearchResult:
    """Every conflict-free way to take ``course_ids`` together, best ``limit`` first.

    ``sections`` should all be from the same term. ``full_section_ids`` marks
    sections with no open seats; they're still allowed (waitlists move) but ranked
    lower.
    """
    if limit < 1:
        raise ValueError("limit must be at least 1")
    wanted = list(dict.fromkeys(normalize_course_id(c) for c in course_ids))
    by_slot: dict[tuple[str, SectionComponent], list[Section]] = defaultdict(list)
    for section in sections:
        if section.course_id in wanted:
            by_slot[(section.course_id, section.component)].append(section)

    missing = tuple(c for c in wanted if not any(key[0] == c for key in by_slot))
    # Most constrained slot first; ties broken by name so results are deterministic.
    slots = [
        sorted(by_slot[key], key=lambda s: s.section_number)
        for key in sorted(by_slot, key=lambda k: (len(by_slot[k]), k[0], k[1].value))
    ]

    search = _Search(
        slots, preferences or Preferences(), frozenset(full_section_ids), limit, max_nodes
    )
    if slots:
        search.run(0, [])
    ranked = [entry[2] for entry in sorted(search.best, reverse=True)]
    return ScheduleSearchResult(tuple(ranked), missing, search.found, search.truncated)


def score(
    schedule: Sequence[Section],
    preferences: Preferences,
    full_section_ids: frozenset[str] = frozenset(),
) -> tuple[int, tuple[str, ...]]:
    """Penalty for one schedule (lower is better), plus a note for each penalty."""
    penalty = 0
    notes: list[str] = []
    by_day: dict[Weekday, list[tuple[time, time]]] = defaultdict(list)

    for section in schedule:
        label = f"{section.course_id}-{section.section_number}"
        for meeting in section.meetings:
            for day in meeting.days:
                by_day[day].append((meeting.start, meeting.end))
            if preferences.earliest_start and meeting.start < preferences.earliest_start:
                penalty += EARLY_CLASS_PENALTY * len(meeting.days)
                notes.append(f"{label} starts at {meeting.start:%H:%M} ({meeting.day_codes})")
            on_free_days = meeting.days & preferences.free_days
            if on_free_days:
                penalty += FREE_DAY_PENALTY * len(on_free_days)
                days = "".join(d.value for d in Weekday if d in on_free_days)
                notes.append(f"{label} meets on a day you wanted free ({days})")
        if section.section_id in full_section_ids:
            penalty += FULL_SECTION_PENALTY
            notes.append(f"{label} has no open seats right now")
        if section.instructor in preferences.preferred_instructors:
            penalty -= PREFERRED_INSTRUCTOR_BONUS
            notes.append(f"{label} is taught by {section.instructor} (preferred)")

    if preferences.minimize_gaps:
        gap_minutes = sum(_idle_minutes(blocks) for blocks in by_day.values())
        if gap_minutes >= 60:
            penalty += GAP_PENALTY_PER_HOUR * (gap_minutes // 60)
            notes.append(f"{gap_minutes / 60:.1f} hours of gaps between classes per week")
    return penalty, tuple(notes)


def _idle_minutes(blocks: list[tuple[time, time]]) -> int:
    """Minutes between consecutive classes on one day (sorted by start time)."""
    ordered = sorted(blocks)
    total = 0
    for (_, prev_end), (next_start, _) in zip(ordered, ordered[1:], strict=False):
        total += max(0, _minutes(next_start) - _minutes(prev_end))
    return total


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute
