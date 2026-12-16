from datetime import UTC, datetime

import pytest

from heelplan.enrollment.history import ChangeKind, EnrollmentHistory, detect_changes
from heelplan.enrollment.models import EnrollmentSnapshot, SeatStatus
from tests.conftest import at


def snap(
    enrolled: int,
    *,
    hour: int = 9,
    capacity: int = 10,
    reserved: int = 0,
    wl_cap: int = 5,
    wl: int = 0,
) -> EnrollmentSnapshot:
    return EnrollmentSnapshot("S1", at(hour), capacity, enrolled, reserved, wl_cap, wl)


@pytest.mark.parametrize(
    ("snapshot", "status"),
    [
        (snap(8), SeatStatus.OPEN),
        (snap(8, reserved=2), SeatStatus.RESERVED_ONLY),
        (snap(10, wl=3), SeatStatus.WAITLIST_OPEN),
        (snap(10, wl=5), SeatStatus.FULL),
        (snap(12, wl=5), SeatStatus.FULL),  # over-enrolled via overrides
    ],
)
def test_status(snapshot: EnrollmentSnapshot, status: SeatStatus) -> None:
    assert snapshot.status is status


def test_snapshot_requires_timezone() -> None:
    with pytest.raises(ValueError):
        EnrollmentSnapshot("S1", datetime(2027, 1, 1), 10, 5)  # noqa: DTZ001
    EnrollmentSnapshot("S1", datetime(2027, 1, 1, tzinfo=UTC), 10, 5)


def test_seat_opening_detected_once_per_transition() -> None:
    assert [c.kind for c in detect_changes(snap(10, hour=9), snap(9, hour=10))] == [
        ChangeKind.SEATS_OPENED
    ]
    assert detect_changes(snap(9, hour=10), snap(8, hour=11)) == []  # still open: no repeat
    assert [c.kind for c in detect_changes(snap(9), snap(10, hour=12))] == [ChangeKind.SEATS_FILLED]


def test_waitlist_changes() -> None:
    kinds = {c.kind for c in detect_changes(snap(10, wl=5), snap(10, hour=10, wl=4))}
    assert kinds == {ChangeKind.WAITLIST_OPENED, ChangeKind.WAITLIST_MOVED}


def test_first_observation_reports_nothing() -> None:
    assert detect_changes(None, snap(5)) == []


def test_history_ignores_stale_or_duplicate_snapshots() -> None:
    history = EnrollmentHistory()
    history.record(snap(10, hour=10))
    assert history.record(snap(9, hour=10)) == []  # same timestamp: duplicate delivery
    assert history.record(snap(9, hour=9)) == []  # older: stale
    assert len(history.snapshots("S1")) == 1
    assert history.record(snap(9, hour=11))[0].kind is ChangeKind.SEATS_OPENED
