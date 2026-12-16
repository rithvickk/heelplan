# ADR 0003: Simulated enrollment data behind a source interface

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Live seat and waitlist counts sit inside authenticated UNC systems. Collecting them
without authorization would mean handling student credentials or evading access
controls, which is unacceptable ethically, legally, and for user trust.

## Decision
Define an `EnrollmentSource` Protocol (`fetch(section_ids) -> snapshots`). Ship a
deterministic `SimulatedEnrollmentSource`. Build history, change detection, watchlists,
notifications, and insights against the protocol. Label simulated data in the API and UI.

## Alternatives considered
- **Scraping ConnectCarolina with a student's login.** Rejected (credentials, ToS, security).
- **Waiting for real data before building anything.** Rejected: blocks learning and product work.

## Consequences
- The whole pipeline is testable today.
- Switching to a real source means writing one class, after written permission. See docs/data-sources.md.
- Insights are only as realistic as the simulator. Don't draw product conclusions from simulated trends.
