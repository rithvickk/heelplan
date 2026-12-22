# Data sources and permissions

| Data | Current source | Status | Path to real data |
|---|---|---|---|
| Course titles, descriptions, credits, gen eds, prerequisites | Imported from the public catalog (`/courses/<subject>/`) into `data/courses.json` | **Auto-parsed, unverified** | Prerequisites are parsed from sentences; ask the Registrar for a structured export |
| Degree requirements (all majors, minors, concentrations) | Imported from the public catalog (`/undergraduate/programs-study/`) into `data/programs/` | **Auto-parsed, unverified** | Check one program line by line, then mark `"status": "verified"` |
| IDEAs in Action gen-ed requirements | Hand-written (`data/programs/gened_ideas_2025.json`) | **Simplified** | Model the remaining components |
| Sections, meeting times, open seats (Spring 2027) | Imported from UNC's public Class Search (`reports.unc.edu/class-search`) into `data/sections/2027_spring.json` | **Real, snapshot** | Re-run `scripts/import_unc_class_search.py` per term. Instructors and rooms are not published there and are never read (ADR 0010) |
| Waitlist history (insight demo) | `SimulatedEnrollmentSource` seeded from `data/enrollment_demo.json` | **Fake** | Only with written authorization from the Registrar / ITS |

## How the catalog import works

```
python scripts/fetch_unc_catalog.py    # downloads ~360 public pages into .cache/ (git-ignored)
python scripts/import_unc_catalog.py   # parses them and rewrites data/courses.json + data/programs/
```

The fetcher only requests paths `robots.txt` allows (`/undergraduate/programs-study/`,
`/courses/`), waits one second between requests, identifies itself in its User-Agent,
and caches every page so re-running the importer never re-downloads. Parsing lives in
`src/heelplan/ingest/unc_catalog.py` (pure functions, tested on HTML snippets in
`tests/ingest/`). Rerun both scripts when a new catalog year is published.

Tables after the first (concentrations, tracks, pathways, "see list below" lists) are
described by hand in `src/heelplan/ingest/unc_concentrations.py`, one entry per major,
after reading each catalog page ([ADR 0011](adr/0011-concentrations-and-course-picks.md)).
The importer prints any entry that no longer matches the page; fix those after a new
catalog year.

## How the class-schedule import works

```
python scripts/import_unc_class_search.py            # Spring 2027 (default)
python scripts/import_unc_class_search.py --offline  # re-parse cached pages only
```

One public page per subject, one request per second, an identifying User-Agent, cached in
`.cache/unc-class-search/` with **HTML comments removed**: UNC hid instructor and room
names in comments on purpose, so HeelPlan never stores or uses them.

## Hard rules
- Never ask for, store, or transmit a student's Onyen or password.
- Never bypass authentication, CAPTCHAs, or rate limits, and never automate registration.
- Don't recover data a publisher deliberately hid (e.g. commented-out markup).
- Respect robots.txt and terms of use. Throttle requests and identify the client honestly.
- Individual waitlist *positions* are personal data. Use them only with authorized access and the student's consent.

## Suggested outreach (do this early; answers take weeks)
Email the Office of the University Registrar (and/or ITS) describing HeelPlan as a
student project. Ask whether there is an approved way to access public course schedule
and aggregate enrollment data, and under what terms. Keep the written reply in your records.
