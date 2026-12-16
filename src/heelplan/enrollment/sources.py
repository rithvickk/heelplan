"""Where enrollment data comes from.

``EnrollmentSource`` is a *Protocol*: any class with a matching ``fetch`` method
qualifies, with no inheritance needed. Today the only implementation is a
simulator. When (and only when) UNC grants authorized access to enrollment data,
you'll write a ``RegistrarEnrollmentSource`` that satisfies the same protocol, and
the monitor, history, watchlist, and API won't change. See docs/data-sources.md.

Rules for any real source: never store student credentials, never bypass
authentication or rate limits, and never automate registration.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

from heelplan.enrollment.models import EnrollmentSnapshot


class SourceUnavailableError(RuntimeError):
    """The upstream source failed (timeout, 5xx, maintenance). Callers should retry later."""


class EnrollmentSource(Protocol):
    name: str

    def fetch(self, section_ids: Sequence[str]) -> list[EnrollmentSnapshot]:
        """Current snapshot for each known section ID (unknown IDs are skipped)."""
        ...


class ManualClock:
    """A clock you advance by hand, so simulations and tests are deterministic."""

    def __init__(self, start: datetime) -> None:
        self._now = start

    def __call__(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class SectionSeed:
    """Starting seat counts for one simulated section."""

    section_id: str
    capacity: int
    enrolled: int
    waitlist_capacity: int = 0
    waitlist_count: int = 0
    reserved_open_seats: int = 0


class SimulatedEnrollmentSource:
    """Fake but plausible enrollment activity: students drop, add, and move off waitlists.

    Seeded RNG, so the same seed always produces the same history, which keeps
    tests reliable.
    """

    name = "simulated"

    def __init__(
        self,
        seeds: Iterable[SectionSeed],
        *,
        seed: int = 42,
        clock: Callable[[], datetime] = utc_now,
        drop_probability: float = 0.25,
        add_probability: float = 0.35,
    ) -> None:
        self._state = {s.section_id: s for s in seeds}
        self._rng = random.Random(seed)
        self._clock = clock
        self._drop_probability = drop_probability
        self._add_probability = add_probability

    def fetch(self, section_ids: Sequence[str]) -> list[EnrollmentSnapshot]:
        snapshots = []
        now = self._clock()
        for section_id in section_ids:
            if section_id not in self._state:
                continue
            state = self._tick(self._state[section_id])
            self._state[section_id] = state
            snapshots.append(
                EnrollmentSnapshot(
                    section_id=section_id,
                    captured_at=now,
                    capacity=state.capacity,
                    enrolled=state.enrolled,
                    reserved_open_seats=min(
                        state.reserved_open_seats, max(0, state.capacity - state.enrolled)
                    ),
                    waitlist_capacity=state.waitlist_capacity,
                    waitlist_count=state.waitlist_count,
                    source=self.name,
                )
            )
        return snapshots

    def _tick(self, s: SectionSeed) -> SectionSeed:
        enrolled, waitlist = s.enrolled, s.waitlist_count
        if enrolled > 0 and self._rng.random() < self._drop_probability:
            enrolled -= 1  # someone drops
            # Most of the time the waitlist fills the freed seat automatically.
            if waitlist > 0 and self._rng.random() < 0.8:
                waitlist -= 1
                enrolled += 1
        if self._rng.random() < self._add_probability:
            if enrolled < s.capacity - s.reserved_open_seats:
                enrolled += 1
            elif waitlist < s.waitlist_capacity:
                waitlist += 1
        return replace(s, enrolled=enrolled, waitlist_count=waitlist)
