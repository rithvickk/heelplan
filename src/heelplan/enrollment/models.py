"""Enrollment snapshots: a section's seat and waitlist counts at one moment.

We never overwrite a snapshot; we append a new one. The history of snapshots is
what makes "seats opened 3 times this week" and later analytics possible. It is
also why the "last updated" time is always available to show students.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class SeatStatus(Enum):
    OPEN = "open"  # unrestricted seats available: anyone eligible can enroll
    RESERVED_ONLY = "reserved_only"  # seats exist, but held for e.g. majors or a class year
    WAITLIST_OPEN = "waitlist_open"  # section full, waitlist has room
    FULL = "full"  # section and waitlist both full


@dataclass(frozen=True)
class EnrollmentSnapshot:
    section_id: str
    captured_at: datetime
    capacity: int
    enrolled: int
    reserved_open_seats: int = 0
    waitlist_capacity: int = 0
    waitlist_count: int = 0
    source: str = "unknown"

    def __post_init__(self) -> None:
        for name in (
            "capacity",
            "enrolled",
            "reserved_open_seats",
            "waitlist_capacity",
            "waitlist_count",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} cannot be negative")
        if self.captured_at.tzinfo is None:
            raise ValueError("captured_at must be timezone-aware (use UTC)")

    @property
    def open_seats(self) -> int:
        # Enrollment can exceed capacity (instructor overrides), so clamp at 0.
        return max(0, self.capacity - self.enrolled)

    @property
    def unrestricted_open_seats(self) -> int:
        return max(0, self.open_seats - self.reserved_open_seats)

    @property
    def waitlist_spots(self) -> int:
        return max(0, self.waitlist_capacity - self.waitlist_count)

    @property
    def status(self) -> SeatStatus:
        if self.unrestricted_open_seats > 0:
            return SeatStatus.OPEN
        if self.open_seats > 0:
            return SeatStatus.RESERVED_ONLY
        if self.waitlist_spots > 0:
            return SeatStatus.WAITLIST_OPEN
        return SeatStatus.FULL
