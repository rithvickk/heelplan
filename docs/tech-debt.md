# Technical debt and known assumptions

Every shortcut gets a line here, with *why* we took it and *when* it must be paid back.

| # | Debt / assumption | Why | Pay back by |
|---|---|---|---|
| 1 | Course and program data is auto-parsed from catalog text and unverified | Parsing human-written sentences is heuristic | Verify one program line by line; ask the Registrar for structured data |
| 2 | `P`, `TR` and `IP` (in progress) grades satisfy any minimum grade | Rules vary by department and weren't researched | Verify UNC policy; model per-requirement exceptions |
| 3 | A course counts toward at most one requirement per program; unlimited across programs | Simple and common, but not universal | Model real double-counting rules per program |
| 4 | Planner is greedy (chain-height list scheduling), not optimal | Fast, explainable, good first version | Phase 5: compare against CP-SAT |
| 5 | Planner assumes every planned course is passed with an A | Plans show what's possible | Fine long-term; surface it in the UI |
| 6 | No non-course prerequisites (standing, admission, permission) | Not representable in the tree yet | Add a `Condition` node type |
| 7 | Watchlist `user_id` comes from the request body | No auth yet | Phase 3: derive from the authenticated session |
| 8 | All state is in memory (history, watchlist); lost on restart | No DB yet | Phase 2 |
| 9 | Dispatcher dedupe keys live in memory | Same | Phase 6: unique constraint in DB or a Redis set |
| 10 | Simulated history is generated at startup | Demo data for insights | Replace when real data exists |
| 11 | Course `offered` seasons default to fall + spring | Unknown for most courses | Fill from historical schedules |
| 12 | Gen-ed model omits the Campus Life Experience and the B.A. disciplinary-distribution rule; overlap between IDEAs components is simplified (`overlaps` flag) | Not course-based, or rules not yet researched | Model them; verify double-counting rules with the IDEAs office |
| 13 | Course credits are a single number (decimals allowed, so 1.5 works) | Simplicity | Support ranges |
| 14 | Schedule generator treats each component (LEC/LAB/REC) independently; any lab pairs with any lecture | Sample data has no linked sections | Model section links when real schedule data arrives |
| 15 | Schedule ranking weights (`scheduling/generator.py`) are guesses | No user research yet | Ask students to pick between ranked options and tune |
| 16 | ~~Importer reads only the first requirements table~~ Paid back in v0.8.0 ([ADR 0011](adr/0011-concentrations-and-course-picks.md)). Still text only: Asian Studies general-concentration language rules, Art History distribution areas, and a few "at least one course from each area" rules | Need per-area counting | Model area minimums inside a choose requirement |
| 17 | Pairs like `ASTR 100/100L` in "choose from" lists are flattened, so a lab can count as one of the choices | Structure isn't in the markup | Parse slash pairs into bundled options |
| 18 | Course credit ranges (`1-3 Credits`) import as the minimum | `Course.credits` is a single int (#13) | Support ranges |
| 19 | Tar Heel Tracker import parses the PDF's text layout and wording | The PDF is a report, not a data format | Re-test against new Tracker PDFs each catalog year; ask for a structured export |
| 20 | "Mark done" trusts the student; it isn't checked against anything | Covers what the catalog can't express | Keep it visible in the plan ("You marked this as done") |
| 21 | ~~Fractional credits import as whole numbers~~ Paid back in v0.5.0: credits are decimals | | |
| 22 | Suggestions from mixed-department lists prefer the program's home department | Approximates "no more than two courses from other departments" | Model per-list department caps |
| 23 | Catalog requirements written only in words are turned into rules by pattern matching ("19.5 credit hours of business electives" -> BUSI 300+; "15 hours outside Kenan-Flagler" -> any non-BUSI course) | Most such sentences name one subject and a level | Check each refined rule against the catalog page; add an advisor review flag |
| 24 | IDEAs Reflection & Integration requirements are planned as zero-credit reminders to pick a course that double-counts | They are usually met by major or focus-capacity courses | Model which courses carry each attribute per term |
| 25 | The heavier-load suggestion tries limits up to 18 credits | UNC's usual cap without a dean's approval | Read the limit from policy data |
| 26 | Course ideas are ranked by double-counting, department and level only | No enrollment, popularity or quality data | Rank by seats and student feedback once real data exists |
| 27 | Rate My Professors is a course search link; ratings aren't shown in HeelPlan | No public API, terms bar scraping, and UNC doesn't publish instructors (ADR 0010) | Use real section instructors from an authorized source, then link professor pages |
| 28 | Spring 2027 sections are a snapshot from UNC's public Class Search; open seats go stale | No live feed without authorization | Re-run the importer before registration; add terms as published |
| 29 | Public Class Search doesn't say lecture vs lab/recitation, so every section is a lecture alternative | Not in the public markup | Pair sections by number pattern (001 vs 601) once verified |
| 25 | Concentration tables are described by a hand-written spec (`ingest/unc_concentrations.py`) | Headings and wording differ on every page | Re-check each catalog year; the importer reports patterns that match nothing |
| 26 | A course that fits a concentration list and a base requirement counts once; the planner picks where | Same as #3 | Model double-counting rules per program |
