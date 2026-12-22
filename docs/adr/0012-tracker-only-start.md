# 12. Start from the Tar Heel Tracker only

**Status:** accepted (v0.8.0)

## Context

The walkthrough offered two starts: import a Tar Heel Tracker PDF, or enter year,
programs, completed courses, grades and gen eds by hand. Every UNC undergraduate has a
Tracker, and it already holds all of that, so the manual path was mostly extra screens
and a second way to get the same answers wrong.

## Decision

- The start screen accepts only a Tracker PDF. "Next" stays blocked until one is
  imported.
- The About you, Taken and Gen eds screens are no longer part of the walkthrough. They
  stay reachable from "Review or change" on the Still need screen, so a student can fix
  what the import got wrong and set the credit load.
- Programs is asked only if the Tracker named none that HeelPlan could match.
- No program is pre-selected any more (it used to default to Computer Science).
- For visitors without a Tracker (the public demo), the start screen offers a made-up
  sample student. Its text is embedded in the page; a test imports it so catalog changes
  can't silently break it.

## Consequences

- A student goes straight from the import to concentration and the plan.
- Students without a Tracker PDF (for example, prospective students) can't plan their own
  path. Revisit if that audience matters.
