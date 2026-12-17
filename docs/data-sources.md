# Data sources and permissions

| Data | Current source | Status | Path to real data |
|---|---|---|---|
| Course titles, descriptions, credits, gen eds, prerequisites | Imported from the public catalog (`/courses/<subject>/`) into `data/courses.json` | **Auto-parsed, unverified** | Prerequisites are parsed from sentences; ask the Registrar for a structured export |
| Degree requirements (all majors, minors, concentrations) | Imported from the public catalog (`/undergraduate/programs-study/`) into `data/programs/` | **Auto-parsed, unverified** | Check one program line by line, then mark `"status": "verified"` |
| IDEAs in Action gen-ed requirements | Hand-written (`data/programs/gened_ideas_2025.json`) | **Simplified** | Model the remaining components |
| Sections and meeting times | Simulated (`data/sections/`) | **Fake** | Public class search, if permitted; otherwise a Registrar data feed |
| Seats and waitlists | `SimulatedEnrollmentSource` | **Fake** | Only with written authorization from the Registrar / ITS |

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

## Hard rules
- Never ask for, store, or transmit a student's Onyen or password.
- Never bypass authentication, CAPTCHAs, or rate limits, and never automate registration.
- Respect robots.txt and terms of use. Throttle requests and identify the client honestly.
- Individual waitlist *positions* are personal data. Use them only with authorized access and the student's consent.

## Suggested outreach (do this early; answers take weeks)
Email the Office of the University Registrar (and/or ITS) describing HeelPlan as a
student project. Ask whether there is an approved way to access public course schedule
and aggregate enrollment data, and under what terms. Keep the written reply in your records.
