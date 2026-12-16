"""Timestamped enrollment history plus change detection.

Change detection compares consecutive snapshots and reports *transitions*:
"seats went from 0 to 2" fires once, not on every poll while seats stay open.
That transition-based design is the first line of defense against duplicate
notifications. The dispatcher's dedupe keys are the second (see watchlist.py).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from heelplan.enrollment.models import EnrollmentSnapshot


class ChangeKind(Enum):
    SEATS_OPENED = "seats_opened"
    SEATS_FILLED = "seats_filled"
    WAITLIST_OPENED = "waitlist_opened"
    WAITLIST_MOVED = "waitlist_moved"


@dataclass(frozen=True)
class EnrollmentChange:
    section_id: str
    kind: ChangeKind
    detected_at: datetime
    message: str


def detect_changes(
    previous: EnrollmentSnapshot | None, current: EnrollmentSnapshot
) -> list[EnrollmentChange]:
    if previous is None:
        return []  # first observation: nothing to compare against
    changes: list[EnrollmentChange] = []

    def add(kind: ChangeKind, message: str) -> None:
        changes.append(EnrollmentChange(current.section_id, kind, current.captured_at, message))

    before, after = previous.unrestricted_open_seats, current.unrestricted_open_seats
    if before == 0 and after > 0:
        add(ChangeKind.SEATS_OPENED, f"{after} open seat(s) available")
    elif before > 0 and after == 0:
        add(ChangeKind.SEATS_FILLED, "No unrestricted seats left")

    if after == 0 and previous.waitlist_spots == 0 and current.waitlist_spots > 0:
        add(ChangeKind.WAITLIST_OPENED, f"{current.waitlist_spots} waitlist spot(s) open")

    if current.waitlist_count < previous.waitlist_count:
        add(
            ChangeKind.WAITLIST_MOVED,
            f"Waitlist shrank from {previous.waitlist_count} to {current.waitlist_count}",
        )
    return changes


class EnrollmentHistory:
    """In-memory store; becomes an ``enrollment_snapshots`` table in Phase 2."""

    def __init__(self) -> None:
        self._snapshots: dict[str, list[EnrollmentSnapshot]] = defaultdict(list)

    def record(self, snapshot: EnrollmentSnapshot) -> list[EnrollmentChange]:
        series = self._snapshots[snapshot.section_id]
        previous = series[-1] if series else None
        if previous is not None and snapshot.captured_at <= previous.captured_at:
            return []  # stale or duplicate delivery: ignore (idempotency)
        series.append(snapshot)
        return detect_changes(previous, snapshot)

    def latest(self, section_id: str) -> EnrollmentSnapshot | None:
        series = self._snapshots.get(section_id)
        return series[-1] if series else None

    def snapshots(self, section_id: str) -> list[EnrollmentSnapshot]:
        return list(self._snapshots.get(section_id, ()))

    def section_ids(self) -> set[str]:
        return set(self._snapshots)
