"""Watchlists and notification dispatch with deduplication.

Delivery can fail halfway (the email provider times out), and polls can be retried.
So the dispatcher remembers a *dedupe key* for every notification it successfully
sent and skips any repeat. A key is only marked as sent *after* the send succeeds,
so failures are retried on the next poll: "at-least-once with dedupe".
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from heelplan.enrollment.history import ChangeKind, EnrollmentChange

logger = logging.getLogger(__name__)

DEFAULT_ALERT_KINDS = frozenset({ChangeKind.SEATS_OPENED, ChangeKind.WAITLIST_OPENED})


@dataclass(frozen=True)
class Notification:
    user_id: str
    change: EnrollmentChange

    @property
    def dedupe_key(self) -> tuple[str, str, str, str]:
        c = self.change
        return (self.user_id, c.section_id, c.kind.value, c.detected_at.isoformat())


class Notifier(Protocol):
    def send(self, notification: Notification) -> None: ...


class InMemoryNotifier:
    """Collects notifications in a list; used in tests and local development."""

    def __init__(self) -> None:
        self.sent: list[Notification] = []

    def send(self, notification: Notification) -> None:
        self.sent.append(notification)


class LoggingNotifier:
    """Writes notifications to the log. Swap for an email/push notifier in Phase 6."""

    def send(self, notification: Notification) -> None:
        logger.info(
            "notify user=%s section=%s kind=%s: %s",
            notification.user_id,
            notification.change.section_id,
            notification.change.kind.value,
            notification.change.message,
        )


class Watchlist:
    def __init__(self) -> None:
        self._subs: dict[str, dict[str, frozenset[ChangeKind]]] = defaultdict(dict)

    def subscribe(
        self, user_id: str, section_id: str, kinds: frozenset[ChangeKind] = DEFAULT_ALERT_KINDS
    ) -> None:
        if not kinds:
            raise ValueError("Subscribe to at least one kind of change")
        self._subs[section_id][user_id] = kinds

    def unsubscribe(self, user_id: str, section_id: str) -> None:
        self._subs.get(section_id, {}).pop(user_id, None)

    def subscribers(self, section_id: str) -> dict[str, frozenset[ChangeKind]]:
        return dict(self._subs.get(section_id, {}))

    def sections_for(self, user_id: str) -> list[str]:
        return sorted(s for s, users in self._subs.items() if user_id in users)

    def watched_sections(self) -> set[str]:
        return {s for s, users in self._subs.items() if users}


class NotificationDispatcher:
    """Sends notifications at most once each; failed sends are retried on later calls.

    Change detection reports each transition only once, so a failed send would be
    lost forever unless we keep it. Failures go into ``_retry`` and are attempted
    again at the start of the next ``dispatch`` call, up to ``max_attempts``.
    """

    def __init__(self, notifier: Notifier, max_attempts: int = 5) -> None:
        self._notifier = notifier
        self._max_attempts = max_attempts
        self._sent_keys: set[tuple[str, str, str, str]] = set()
        self._retry: dict[tuple[str, str, str, str], tuple[Notification, int]] = {}

    @property
    def pending_retries(self) -> int:
        return len(self._retry)

    def dispatch(
        self, changes: Iterable[EnrollmentChange], watchlist: Watchlist
    ) -> list[Notification]:
        queue = [(n, attempts) for n, attempts in self._retry.values()]
        self._retry.clear()
        for change in changes:
            for user_id, kinds in watchlist.subscribers(change.section_id).items():
                if change.kind in kinds:
                    queue.append((Notification(user_id, change), 0))

        delivered = []
        for notification, attempts in queue:
            key = notification.dedupe_key
            if key in self._sent_keys:
                continue
            try:
                self._notifier.send(notification)
            except Exception:  # one bad delivery must not stop the others
                if attempts + 1 < self._max_attempts:
                    self._retry[key] = (notification, attempts + 1)
                    logger.warning(
                        "Notification failed (attempt %d), will retry: %s",
                        attempts + 1,
                        key,
                        exc_info=True,
                    )
                else:
                    logger.error(
                        "Notification dropped after %d attempts: %s",
                        attempts + 1,
                        key,
                        exc_info=True,
                    )
                continue
            self._sent_keys.add(key)
            delivered.append(notification)
        return delivered
