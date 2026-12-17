# ADR 0007: Import a Tar Heel Tracker PDF, reading it in the browser

**Status:** accepted (2026-12)

## Context
Answering every question by hand is slow for a student who is a year or more in: they
would tick dozens of courses and gen eds. UNC's degree audit, the Tar Heel Tracker,
already lists their programs, every course with its grade and term, which requirements
are satisfied, and their credit totals, and students can save it as a PDF summary.

That PDF is personal academic data (name, PID, grades). On the static GitHub Pages demo,
HeelPlan promises that nothing entered leaves the device.

## Decision
- The browser extracts the PDF's text with pdf.js, loaded from a CDN only when a file is
  chosen. The PDF is never uploaded anywhere; only its text goes to HeelPlan's
  `POST /tracker/import`, which on the demo is the same Python running in the page.
- The report is laid out in two columns, so extraction reads each page's header full
  width, then its left column, then its right column, one visual line per line.
- `ingest/tar_heel_tracker.py` keeps two steps apart:
  `parse_tracker(text)` reads the report into plain data (programs, course rows,
  satisfied headings, hours) with no knowledge of HeelPlan; `to_import(...)` maps that
  onto HeelPlan (program IDs, catalog courses, IDEAs requirement keys, next term, class
  year). Each is unit-tested with a made-up report, never a real one.
- Nothing is stored. The result pre-fills the wizard, and every step stays editable.
- Requirements HeelPlan can't verify from courses (approved substitutions, rules
  written in words, gen eds met by transfer credit) can be marked done by the student:
  `satisfied_requirements` on the plan request, shown as "You marked this as done".

## Consequences
- A student with a Tracker gets a pre-filled plan in a few seconds; one without it
  still has the manual path.
- The parser depends on the PDF's layout and wording. If UNC changes it, parsing
  degrades to "nothing found", and the UI says so and offers the manual path.
- In-progress courses import with grade `IP` and are planned as if passed.
- Tracker rows that aren't catalog courses (generic electives, `GENR` gen-ed transfer
  credit) count toward total credits only; satisfied gen eds still come through from
  the report's headings.
