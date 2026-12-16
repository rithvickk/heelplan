from datetime import timedelta

from heelplan.catalog.models import Section
from heelplan.enrollment.history import EnrollmentHistory
from heelplan.enrollment.insights import MIN_SNAPSHOTS_FOR_TREND, build_insight, compute_trend
from heelplan.enrollment.models import EnrollmentSnapshot
from tests.conftest import at


def record_series(
    history: EnrollmentHistory,
    section_id: str,
    waitlists: list[int],
    *,
    enrolled: int = 10,
    capacity: int = 10,
    every: timedelta,
) -> None:
    start = at(0)
    for i, wl in enumerate(waitlists):
        history.record(
            EnrollmentSnapshot(section_id, start + every * i, capacity, enrolled, 0, 20, wl)
        )


def test_trend_requires_enough_data() -> None:
    history = EnrollmentHistory()
    record_series(history, "S1", [5, 4, 3], every=timedelta(hours=12))
    trend, note = compute_trend(history.snapshots("S1"))
    assert trend is None and "Not enough history" in note


def test_trend_measures_waitlist_clearing() -> None:
    history = EnrollmentHistory()
    # 12 observations, 4 hours apart = 44 hours; waitlist falls 12 -> 1 (11 cleared)
    record_series(history, "S1", list(range(12, 0, -1)), every=timedelta(hours=4))
    trend, _ = compute_trend(history.snapshots("S1"))
    assert trend is not None
    assert trend.students_cleared == 11
    assert trend.cleared_per_day == round(11 / (44 / 24), 2)
    assert trend.estimated_days_to_reach(6) is not None


def test_insight_suggests_open_alternative_that_fits(sections: list[Section]) -> None:
    comp210_001, comp210_002, comp211, _ = sections
    history = EnrollmentHistory()
    record_series(
        history, comp210_001.section_id, [8] * MIN_SNAPSHOTS_FOR_TREND, every=timedelta(hours=3)
    )
    record_series(history, comp210_002.section_id, [0], enrolled=5, every=timedelta(hours=1))

    insight = build_insight(comp210_001, history, [comp210_001, comp210_002])
    text = " ".join(insight.actions)
    assert "waitlist has room" in text
    assert "Section 002" in text and "fits your schedule" in text

    # With COMP 211 (TR 14:30) in the schedule, section 002 (TR 14:00) conflicts.
    conflicted = build_insight(comp210_001, history, [comp210_001, comp210_002], [comp211])
    assert "conflicts with your current schedule" in " ".join(conflicted.actions)


def test_insight_without_data_says_so(sections: list[Section]) -> None:
    insight = build_insight(sections[0], EnrollmentHistory(), sections)
    assert insight.snapshot is None
    assert "don't have enrollment data" in insight.actions[0]
