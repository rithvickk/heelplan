# 11. Concentrations and picking a course for each slot

**Status:** accepted (v0.8.0)

## Context

The importer read only each program page's first requirements table (tech debt #16).
Concentrations, tracks, pathways and the "see list below" lists all live in later
tables, so a Data Science B.A. student never chose a concentration, and placeholders like
"Two electives from the list below" offered no courses. Students also wanted to decide
which course fills a slot, and in which semester, instead of only accepting suggestions.

## Decision

- **Read every table.** `ingest/unc_catalog.page_sections` returns each table on a page
  with its heading and intro prose.
- **Describe the later tables by hand.** Every major with more than one table was
  reviewed against its catalog page. `ingest/unc_concentrations.SPECS` says, per major,
  what each later table is:
  - a *fill*: the list behind a base placeholder ("from the list below");
  - a concentration *option*, of four kinds:
    - `requirements`: the table is the option's own requirements;
    - `list`: the table is a list to choose from, sized like the placeholder it replaces;
    - `whole`: the option replaces the entire base (tracks such as Physics B.A. options);
    - `focus`: a pathway that changes nothing required, only which courses are suggested
      first (Computer Science pathways).
  The importer reports any pattern that matches nothing, so a catalog change is noticed.
  Majors that UNC publishes as separate pages ("Asian Studies Major, B.A.–Chinese
  Concentration") are grouped into a *family* by name, and the student picks the variant
  in the same step.
- **A Focus step in the wizard** appears only when a chosen major has concentrations. A
  required question must be answered ("Not sure yet" is allowed and keeps placeholders,
  with a warning in the plan).
- **Course picks.** Every open slot in the plan carries up to 40 ranked
  `alternatives`; the UI shows them as a drop-down. Choosing one sends a `CoursePick`
  (course, requirement, term). The planner selects picks before anything else, schedules
  each no earlier than its term, and warns when prerequisites force it later. Picking a
  course for a free elective is allowed too, so majors made only of electives are fully
  choosable.

## Consequences

- 34 majors gained 175 concentration options; 70 program files changed in the re-import,
  each checked by diff.
- The spec is hand-maintained: a new catalog year needs a re-check (the importer's
  problem report and `tests/data/test_sample_data.py` catch most drift).
- Some rules are still text only (tech debt #16, #25).
