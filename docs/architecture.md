# Architecture

HeelPlan is a **modular monolith**: one deployable Python application, organized into
modules with clear boundaries. We chose this over microservices because one developer
and zero users don't need distributed-systems problems
([ADR 0001](adr/0001-modular-monolith-framework-free-domain.md)).

## Layers

```
        Browser (web/index.html now, React in Phase 4)
                       │  HTTP + JSON   (live demo: api/browser.py inside Pyodide, ADR 0005)
┌──────────────────────▼───────────────────────────────────────┐
│ api/            routes: parse request → call domain → schema │  knows HTTP + Pydantic
│ api/container   builds everything once at startup (DI)       │
├──────────────────────────────────────────────────────────────┤
│ planning/  requirements/  prerequisites/  scheduling/        │  DOMAIN: pure Python,
│ catalog/   enrollment/    common.py                          │  no frameworks, no I/O
├──────────────────────────────────────────────────────────────┤
│ ingest/  (JSON + UNC catalog parser → PostgreSQL in Phase 2) │  data in/out
│ ingest/tar_heel_tracker  (degree-audit text → profile, 0007) │
│ enrollment/sources  (simulated today → authorized API later) │  external integrations
└──────────────────────────────────────────────────────────────┘
```

**The dependency rule:** arrows point inward and down. `api` imports domain modules;
domain modules never import `api`, FastAPI, Pydantic, or (later) SQLAlchemy. This is
what lets 120+ tests run in under two seconds with no server or database.

## Module dependencies (no cycles allowed)

```
common  ◄── prerequisites.expressions ◄── catalog ◄── prerequisites.graph
                                             ▲
                         requirements ───────┘
                              ▲
                          planning ──► scheduling ◄── enrollment
```

## Key data flows

**Generate a plan** (`POST /plans/generate`)
1. `StudentProfileIn` (Pydantic) validates the JSON and converts it to a domain `StudentProfile`.
2. `DegreePlanner.generate` runs six passes (evaluate, select, close over prerequisites, schedule, fill, suggest). Schedule + fill run up to three times, reserving 2, 1, then 0 gen-ed slots per semester, and keep the most front-loaded plan that is no worse than the plain one. See the module docstring in `planning/planner.py`.
3. `PlanOut.from_domain` converts the result back to JSON.

**What if I delay a course?** (`GET /courses/{s}/{n}/impact`, `POST /plans/delay`)
`DependencyGraph.longest_distances_from` gives the minimum terms each dependent must wait.
`delay_in_plan` moves the course to its next offered term, then repeats "push back any dependent
whose prerequisites now finish too late" until nothing changes (a fixed point), and the result
is re-checked by `validate_plan`.

**Monitor enrollment** (today: startup and the dev endpoint; Phase 6: Celery beat)
```
EnrollmentSource.fetch ─► EnrollmentHistory.record ─► detect_changes ─► NotificationDispatcher
   (simulated)              (append-only snapshots)    (transitions only)   (dedupe + retry)
```

**Waitlist insight** (`GET /enrollment/sections/{id}/insight`)
latest snapshot + `compute_trend(history)` + sibling sections × `fits_schedule` → rule-based actions.

**Build a weekly schedule** (`POST /schedules/generate`)
sections for the term, grouped into (course, component) slots → backtracking search, fewest-options
slot first, pruning with `fits_schedule` → each full combination scored by `score()` (early classes,
free days, gaps, full sections, preferred instructors) → best `limit` kept in a heap.

## Key modeling decisions

- **Course ≠ Section.** A catalog entry is separate from a term-specific offering, and seat counts live in neither: they're time-series snapshots.
- **Prerequisites are trees** (`AllOf`/`AnyOf`/`CourseReq`), and the dependency graph is *derived* from them ([ADR 0002](adr/0002-prerequisites-as-expression-trees.md)).
- **Requirements are data** (JSON per program per catalog year). A new major is a new file.
- **Enrollment sources sit behind a Protocol** ([ADR 0003](adr/0003-simulated-enrollment-source.md)).
- **Every planner output carries a disclaimer**, and draft programs say they're drafts.

## Where each future phase plugs in

| Phase | Change | What stays untouched |
|---|---|---|
| 2 Database | `catalog/` gets a SQL repository; `EnrollmentHistory` gets a table | planner, evaluator, routes' logic |
| 3 Auth | `api/` gets auth dependencies; user-owned plans and watchlists | domain modules |
| 4 Frontend | `frontend/` (React + TS) calls the same API | backend |
| 5 Scheduling | `scheduling/generator.py` (backtracking: done); OR-Tools next | conflict detection |
| 6 Workers | `tasks/` with Celery calling `poll_once`; email notifier | monitor logic |
| 7 Production | Dockerfile, compose, deploy, structured logs | application code |
