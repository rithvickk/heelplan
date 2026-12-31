# 13. Plan the way an advisor sequences courses

**Status:** accepted (v0.11.0)

## Context

A sweep that planned a first-year student in every major and concentration (237 plans)
found plans that were valid on paper but not the way anyone would take the courses:

- PHYS 401 in the first fall, PHYS 118 two years later; CHEM 101L before CHEM 101. The
  importer skipped every "pre- or corequisite" clause, so such courses looked like they
  had no requirements at all. A lowercase "corequisite," was also read as a prerequisite
  (NURS 484 needed NURS 410 first, while NURS 410 needed NURS 484 alongside).
- Every STEM plan started at MATH 110, because "or placement by the department" can't
  be read from a transcript. MATH 110 -> 130 -> 231 -> 232 -> 233 -> 383 made physics late.
- ENGL 105, the first-year seminar and the language requirement landing in junior year.
- A 300-level history seminar in the first spring; the last two years all free electives.
- "One course from each of the Pillars of Sustainability" and "four courses from the
  following lists" read as "take every course in every list" (the Neuroscience minor
  asked for 39 courses).

## Decision

- **Pre- or corequisites** are their own field, ``Course.concurrent``: met by a course
  finished earlier *or taken the same semester*. The scheduler fills a semester in
  passes, adding a course together with what it needs alongside; validation and the
  "delay a course" cascade check it too. The importer drops any such link that
  contradicts a prerequisite chain.
- **Placement**: the student says where they start in math (MATH 110, 130 or 231). The
  courses below count as done for prerequisites only: no credit, no requirement met.
  Likewise anything a passed course certainly required (passing MATH 231 implies MATH
  110 and 130; only courses needed on every branch of an "or" count).
- **Order inside a semester**: the student's picks and first-year courses, then First-Year
  Foundations slots (split over fall and spring), then gateway courses (ones that unlock
  others, longest chain first), then gen eds (up to two), then everything else.
  Reflection-and-Integration reminders go in the second half of the plan.
- **Pacing by level**: 300-level courses from sophomore year, 400s from junior year,
  500+ late in junior year; a relaxed pace if that's too slow; none as a last resort.
  At most 10 credits of one subject a semester (13 for juniors and seniors), dropped if
  keeping it would cost a semester.
- **One yardstick**: plans are built from the most to the least paced and front-loaded,
  and the first that is no worse than the plain greedy plan (no extra unscheduled
  courses, no later graduation) wins. Good sequencing never costs a semester.
- **Prerequisite cost** counts the whole chain still missing, not just the first step,
  against what the plan already includes: an elective whose prerequisite is already
  planned costs nothing extra. Between equal choices the lower-level course wins, and a
  graduate course (600+) is a last resort. Courses the student's picks need are
  scheduled first, so a pick doesn't wait behind them.
- **Recommended isn't required**: "BIOL 260 recommended", "recommended BMME 521" and
  "a methods course is recommended, but not required; examples include..." are not
  imported as prerequisites.
- **Swaps say what they cost**: each alternative in a Swap menu carries the courses it
  would add. The menu groups them: fits now; fits a later semester; adds prerequisites
  (listed). If a swap still makes the plan longer, the page says so and offers an undo.
- **Area lists** under a "choose from the following" row become that row's options,
  unless the row is a distribution rule ("the nine courses must include...") or the lists
  offer less than twice the courses needed.

## Consequences

- In the sweep, every plan is valid (no course before its prerequisites), first-year
  requirements land in the first year in almost every major, and STEM plans with
  calculus placement graduate on time far more often.
- A plan takes up to a few times longer to build (several attempts), still well under a
  second in the browser.
- Swapping a course rarely changes the graduation term: in a simulation of every Swap
  choice on two plans (275 swaps) none added a semester, down from 5.
- Placement and pacing are heuristics. A student who places differently, or a major
  whose real sequence differs from the level rule, can move courses on the plan page.
