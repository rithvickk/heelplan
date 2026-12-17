# 8. Ask for a graduation goal instead of assuming four years

**Status:** accepted (v0.5.0)

## Context

The planner used to assume a four-year timeline from the student's class year and plan
to that. Students who want to finish early, or who are already behind, saw plans that
ran past the date they actually cared about, with only a generic "consider summer
courses" warning.

Two bugs made it worse: Reflection & Integration gen eds (research, high-impact,
interdisciplinary...) were each planned as an extra 3-credit course, though they are
normally met by courses taken anyway; and catalog requirements written only in words
("19.5 credit hours of business electives") could never be checked, so they stayed
"still needed" and filled the plan with placeholders.

## Decision

- The wizard asks **"When do you want to graduate?"** (About step; on the import card
  for Tracker users). The default is the four-year term, so nothing changes for
  students who skip it. The API takes it as `target_graduation`.
- When a plan runs late, the planner re-plans with heavier loads, from the student's
  limit up to 18 credits, and reports the lightest one that fits as
  `suggested_max_credits`. The UI offers it as one button. If even 18 won't do, the
  plan says so.
- Requirements that double-count (`overlaps`) become zero-credit reminders, not courses.
- The catalog importer turns single-subject wording into real rules and drops "fill to
  120 credits" rows, which the planner already handles.
- Credits are decimals, so 1.5-credit business courses add up correctly.

## Consequences

- Plan generation can run up to a few extra times when a plan is late. Measured at
  under 0.5 s for a CS + business double major; acceptable in the browser demo.
- Text-to-rule conversion is heuristic (tech debt #23); unclear wording is left as a
  placeholder rather than guessed.
