# Backlog

Order matters: finish MVP items before improvements. Move items to "Done" with the PR link.

## MVP (must work for beta)
- [ ] **Verify CS B.S. requirements** for one catalog year against the official catalog; flip status to `verified`
- [x] ~~Expand `courses.json`~~: every course is imported from the catalog (#7)
- [ ] Phase 2: PostgreSQL schema + SQLAlchemy + Alembic; JSON → DB import script
- [ ] Phase 3: user accounts (registration, login, password hashing via a library), saved plans
- [ ] Phase 3: watchlists tied to authenticated users (remove `user_id` from request bodies)
- [ ] Phase 4: React + TS frontend: catalog, planner grid, plan validation feedback
- [ ] Phase 7: deploy, CD to a host, basic monitoring (Docker image + CI build: done in #1)

## Improvements
- [ ] Planner: balance credits per semester; front-load gen eds even for heavy double majors
- [ ] Planner: honor a target graduation term and summer sessions
- [ ] Planner: explain *why* each semester is ordered as it is
- [ ] Non-course prerequisites (class standing, program admission, instructor permission)
- [ ] Course credit ranges (e.g. 1-3 credits) and repeatable courses
- [ ] Schedule generator: linked sections (a lab that must go with a specific lecture)
- [ ] Walking time between buildings in conflict detection
- [ ] Drag-and-drop planner UI
- [ ] Email notifier + notification preferences (Phase 6)
- [ ] Celery + Redis scheduled polling (Phase 6)
- [ ] Structured JSON logging + request IDs (Phase 7)

## Future (only after real usage)
- [ ] Enrollment analytics dashboard (needs real, authorized historical data)
- [ ] Seat-availability probability estimates
- [ ] OR-Tools CP-SAT schedule optimization; compare with the greedy planner
- [ ] Course recommendations by interests and career goals
- [ ] More majors and minors

## Done
- [x] v0.1 domain core, API, sample data, dev UI, CI (initial scaffold)
- [x] Release polish: Dockerfile, CI on 3.12 + 3.14, image smoke test (#1)
- [x] "What if I delay this course?": `GET /courses/{s}/{n}/impact`, `POST /plans/delay` (#2)
- [x] Schedule builder: backtracking over sections with conflict pruning, ranked by preferences (#3)
- [x] Planner: front-load gen eds instead of leaving them for the end (#4)
- [x] v0.2.0: README, screenshots, license, release (#5)
- [x] Live demo on GitHub Pages, running in the browser with Pyodide (#6)
- [x] Import every program and course from the UNC catalog; selection-based UI (#7)
