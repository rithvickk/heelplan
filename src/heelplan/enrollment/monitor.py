"""One polling cycle: fetch -> record -> detect changes -> notify.

``poll_once`` is a plain function on purpose. Today the API calls it (and a dev
endpoint lets you trigger it by hand). In Phase 6 a Celery beat schedule calls the
exact same function every few minutes. The scheduling mechanism changes; the logic
doesn't.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field

from heelplan.enrollment.history import EnrollmentChange, EnrollmentHistory
from heelplan.enrollment.sources import EnrollmentSource, SourceUnavailableError
from heelplan.enrollment.watchlist import Notification, NotificationDispatcher, Watchlist

logger = logging.getLogger(__name__)


@dataclass
class PollResult:
    snapshots_recorded: int = 0
    changes: list[EnrollmentChange] = field(default_factory=list)
    notifications: list[Notification] = field(default_factory=list)
    error: str | None = None


def poll_once(
    source: EnrollmentSource,
    history: EnrollmentHistory,
    watchlist: Watchlist,
    dispatcher: NotificationDispatcher,
    section_ids: Iterable[str] | None = None,
) -> PollResult:
    ids = sorted(set(section_ids) if section_ids is not None else watchlist.watched_sections())
    result = PollResult()
    if not ids:
        return result
    try:
        snapshots = source.fetch(ids)
    except SourceUnavailableError as exc:
        # Degrade gracefully: keep serving the last known data, try again next cycle.
        logger.warning("Enrollment source %s unavailable: %s", source.name, exc)
        result.error = str(exc)
        return result

    for snapshot in snapshots:
        result.changes.extend(history.record(snapshot))
    result.snapshots_recorded = len(snapshots)
    result.notifications = dispatcher.dispatch(result.changes, watchlist)
    logger.info(
        "poll source=%s sections=%d changes=%d notifications=%d",
        source.name,
        len(ids),
        len(result.changes),
        len(result.notifications),
    )
    return result
