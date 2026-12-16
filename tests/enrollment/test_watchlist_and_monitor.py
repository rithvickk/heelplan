from heelplan.enrollment.history import ChangeKind, EnrollmentChange, EnrollmentHistory
from heelplan.enrollment.models import EnrollmentSnapshot
from heelplan.enrollment.monitor import poll_once
from heelplan.enrollment.sources import (
    ManualClock,
    SectionSeed,
    SimulatedEnrollmentSource,
    SourceUnavailableError,
)
from heelplan.enrollment.watchlist import (
    InMemoryNotifier,
    Notification,
    NotificationDispatcher,
    Watchlist,
)
from tests.conftest import at


def change(kind: ChangeKind = ChangeKind.SEATS_OPENED, hour: int = 10) -> EnrollmentChange:
    return EnrollmentChange("S1", kind, at(hour), "msg")


def test_only_subscribers_get_only_kinds_they_asked_for() -> None:
    watchlist = Watchlist()
    watchlist.subscribe("alice", "S1")
    watchlist.subscribe("bob", "S2")
    notifier = InMemoryNotifier()
    NotificationDispatcher(notifier).dispatch(
        [change(), change(ChangeKind.WAITLIST_MOVED)], watchlist
    )
    assert [(n.user_id, n.change.kind) for n in notifier.sent] == [
        ("alice", ChangeKind.SEATS_OPENED)
    ]


def test_duplicate_changes_notify_once() -> None:
    watchlist = Watchlist()
    watchlist.subscribe("alice", "S1")
    notifier = InMemoryNotifier()
    dispatcher = NotificationDispatcher(notifier)
    dispatcher.dispatch([change()], watchlist)
    dispatcher.dispatch([change()], watchlist)  # e.g. a retried poll
    assert len(notifier.sent) == 1


class FlakyNotifier:
    def __init__(self, failures: int) -> None:
        self.failures, self.sent = failures, []

    def send(self, notification: Notification) -> None:
        if self.failures > 0:
            self.failures -= 1
            raise ConnectionError("email provider timeout")
        self.sent.append(notification)


def test_failed_sends_are_retried_on_next_dispatch() -> None:
    watchlist = Watchlist()
    watchlist.subscribe("alice", "S1")
    notifier = FlakyNotifier(failures=1)
    dispatcher = NotificationDispatcher(notifier)
    assert dispatcher.dispatch([change()], watchlist) == []
    assert dispatcher.pending_retries == 1
    delivered = dispatcher.dispatch([], watchlist)  # next poll, no new changes
    assert len(delivered) == 1 and dispatcher.pending_retries == 0


def test_retries_give_up_after_max_attempts() -> None:
    watchlist = Watchlist()
    watchlist.subscribe("alice", "S1")
    dispatcher = NotificationDispatcher(FlakyNotifier(failures=99), max_attempts=2)
    dispatcher.dispatch([change()], watchlist)
    dispatcher.dispatch([], watchlist)
    assert dispatcher.pending_retries == 0


def test_simulated_source_is_deterministic_for_a_seed() -> None:
    seeds = [SectionSeed("S1", 50, 50, 10, 5)]

    def run() -> list[tuple[int, int]]:
        source = SimulatedEnrollmentSource(seeds, seed=7, clock=ManualClock(at(0)))
        return [(s.enrolled, s.waitlist_count) for _ in range(20) for s in source.fetch(["S1"])]

    assert run() == run()


class ScriptedSource:
    """Returns pre-written snapshots, one batch per fetch: a test double."""

    name = "scripted"

    def __init__(self, batches: list[list[EnrollmentSnapshot]]) -> None:
        self._batches = iter(batches)

    def fetch(self, section_ids):  # type: ignore[no-untyped-def]
        return next(self._batches)


def test_poll_once_records_history_and_notifies() -> None:
    full = EnrollmentSnapshot("S1", at(9), 30, 30, 0, 10, 0)
    opened = EnrollmentSnapshot("S1", at(10), 30, 29, 0, 10, 0)
    still_open = EnrollmentSnapshot("S1", at(11), 30, 28, 0, 10, 0)
    source = ScriptedSource([[full], [opened], [still_open]])
    history, watchlist = EnrollmentHistory(), Watchlist()
    watchlist.subscribe("alice", "S1")
    notifier = InMemoryNotifier()
    dispatcher = NotificationDispatcher(notifier)
    for _ in range(3):
        poll_once(source, history, watchlist, dispatcher)
    assert len(history.snapshots("S1")) == 3
    assert [n.change.kind for n in notifier.sent] == [ChangeKind.SEATS_OPENED]


class DownSource:
    name = "down"

    def fetch(self, section_ids):  # type: ignore[no-untyped-def]
        raise SourceUnavailableError("503 from upstream")


def test_poll_once_survives_source_outage() -> None:
    watchlist = Watchlist()
    watchlist.subscribe("alice", "S1")
    result = poll_once(
        DownSource(), EnrollmentHistory(), watchlist, NotificationDispatcher(InMemoryNotifier())
    )
    assert result.error == "503 from upstream"
    assert result.snapshots_recorded == 0
