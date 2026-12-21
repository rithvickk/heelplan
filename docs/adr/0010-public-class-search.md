# 10. Real Spring 2027 sections from UNC's public Class Search

**Status:** accepted (v0.7.0)

## Context

Sections were simulated (11 sample sections, "Staff" instructors), so the schedule
builder could only demo a few courses. Students also asked for professor ratings, which
need to know who teaches each section.

UNC publishes a public, login-free Class Search at reports.unc.edu/class-search: for each
section it shows the section and class numbers, title, credit hours, meeting dates,
schedule, instruction mode and available seats. Instructor and room were removed from
the public page ("removed based on request 316692"); they remain only inside HTML
comments in the page source.

## Decision

- `scripts/import_unc_class_search.py` fetches one page per subject for **Spring 2027**
  (one request per second, honest User-Agent, cached, re-parsable offline) and writes
  `data/sections/2027_spring.json`. The parser lives in `ingest/unc_class_search.py`.
- **HTML comments are stripped before anything is parsed or cached.** UNC chose not to
  publish instructors and rooms; HeelPlan respects that and never stores or shows them.
  Consequently, per-professor Rate My Professors links are not built (ADR 0009's
  course-level search link stays).
- `available_seats` is shown as a dated snapshot ("open seats when last checked"), never
  as live data, and the schedule builder can skip sections with no open seats.
- Course ideas for a term with section data only suggest courses actually offered.
- The waitlist-insight demo keeps its SIMULATED numbers, now in
  `data/enrollment_demo.json`, attached to real section IDs and labelled as simulated.

## Consequences

- The schedule builder covers every course with Spring 2027 sections (~10x more data;
  the in-browser demo's data download grows accordingly).
- Lectures, labs and recitations aren't distinguished on the public page, so every
  section is treated as a lecture alternative (tech debt #14 still applies).
- Re-run the importer before a semester to refresh seats; add terms as UNC publishes them.
