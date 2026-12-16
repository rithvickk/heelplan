# ADR 0002: Prerequisites as AND/OR expression trees

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Real prerequisites look like "COMP 210 (C or better) AND (COMP 283 OR MATH 381)".
A graph edge can say "A before B", but it can't express OR or minimum grades.

## Decision
Represent each course's prerequisites as a tree of `CourseReq` (with `min_grade`),
`AllOf`, and `AnyOf` nodes, and evaluate it recursively. Derive the course
dependency graph (for topological sort, cycle detection, and chain heights) from the
trees, treating every referenced course as a *potential* predecessor.

## Alternatives considered
- **Edges only.** Simple, but wrong for OR requirements.
- **Free-text prerequisites plus regex.** Fragile, and can't be computed with.
- **A boolean logic library or SAT solver.** Overkill for now. Revisit if rules get exotic (e.g. "any two of").

## Consequences
- Data entry needs structure (`{"all": [...]}`, `{"any": [...]}`).
- The graph over-approximates for OR nodes (ancestors include all alternatives). This is acceptable for ordering heuristics.
- Non-course conditions ("junior standing", "admission to the major") aren't modeled yet. See tech-debt.
