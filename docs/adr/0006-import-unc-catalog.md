# ADR 0006: Import courses and programs from the public UNC catalog

**Status:** accepted (2026-12)

## Context
Students should pick their programs and completed courses from lists, not type them.
That needs every UNC program and course, which hand-entered JSON can't provide.
catalog.unc.edu publishes all of it as public HTML, and its robots.txt allows
`/undergraduate/programs-study/` and `/courses/`.

## Decision
- `scripts/fetch_unc_catalog.py` downloads those pages politely (1 request/second,
  identifying User-Agent, cached so it never re-downloads).
- `src/heelplan/ingest/unc_catalog.py` parses them with pure, tested functions;
  `scripts/import_unc_catalog.py` cleans cross-references (unknown courses, prerequisite
  cycles), validates every record with the app's own loader, and writes `data/`.
- The generated JSON is committed, so the app and the demo never contact UNC at runtime.
- Anything the parser can't turn into a rule is kept as the catalog's own words and shown
  to the student as something to confirm with an advisor, rather than guessed.

## Consequences
- 198 programs and ~7,100 undergraduate courses are selectable; refreshing for a new
  catalog year is two commands.
- Parsing is heuristic. Everything stays `draft` until a person verifies it, and known
  gaps are listed in `docs/tech-debt.md` (#16-#18).
- Catalog markup changes could break the parser; the HTML-snippet tests in
  `tests/ingest/` document the structure it expects.
