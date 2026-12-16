# HeelPlan

Course planning for UNC Chapel Hill students. Tell HeelPlan your programs, year,
credits, and completed courses. It builds a semester-by-semester plan to graduation,
flags prerequisite and requirement gaps, and helps you get into full classes.

> **Not an official degree audit.** Degree requirements and course data in `data/`
> are **unverified drafts**, and enrollment numbers are **simulated**. Always confirm
> with your advisor and UNC's official tools.

## What works today (v0.1)

| Feature | Where |
|---|---|
| Course catalog search and filter | `GET /courses` · `src/heelplan/catalog/` |
| AND/OR prerequisite engine with minimum grades | `src/heelplan/prerequisites/` |
| Degree requirements (CS B.S., CS B.A., BSBA, IDEAs gen eds) as data | `data/programs/` · `src/heelplan/requirements/` |
| **Plan generator**: semesters to graduation, 120 credits, retakes, AP credit | `POST /plans/generate` · `src/heelplan/planning/planner.py` |
| Plan validator for student-built plans | `POST /plans/validate` |
| **What if I delay a course?** Dependents and cascading slips | `GET /courses/{s}/{n}/impact` · `POST /plans/delay` · `src/heelplan/planning/impact.py` |
| Time-conflict detection | `src/heelplan/scheduling/` |
| **Waitlist helper**: status, trend, alternatives, next steps | `GET /enrollment/sections/{id}/insight` |
| Watchlists with deduplicated, retried notifications | `src/heelplan/enrollment/` |
| **Schedule builder**: every conflict-free section combination, ranked by preferences | `POST /schedules/generate` · `src/heelplan/scheduling/generator.py` |
| Dev web UI | `http://127.0.0.1:8000/` |

## Quick start (Windows PowerShell; macOS/Linux notes inline)

```powershell
git clone https://github.com/rithvickk/heelplan.git; cd heelplan
python -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"             # installs the app + test/lint tools, editable
copy .env.example .env              # macOS/Linux: cp .env.example .env

uvicorn heelplan.api.main:create_app --factory --reload
```

Then open <http://127.0.0.1:8000> (the UI) or <http://127.0.0.1:8000/docs> (interactive API docs).

### Or run it in Docker

```powershell
docker build -t heelplan .
docker run --rm -p 8000:8000 heelplan
```

The image is a two-stage build (see `Dockerfile`): build a wheel, then install only the
wheel and `data/` into a slim image that runs as a non-root user.

## Everyday commands

```powershell
pytest                      # run all tests
pytest tests/planning -v    # one folder, verbose
pytest -k retake            # tests whose name matches "retake"
pytest --cov=heelplan       # with a coverage report
ruff check .                # lint
ruff format .               # auto-format
mypy                        # static type check (strict)
```

CI (`.github/workflows/ci.yml`) runs lint, format check, mypy, and tests on Python 3.12 and 3.14,
then builds the Docker image and smoke-tests `/health`, on every push and pull request.

## Project layout

```
src/heelplan/
  common.py          Grade, Term, course-ID helpers shared by everything
  catalog/           Course, Section, MeetingTime; Catalog repository; search
  prerequisites/     expressions.py (AND/OR trees) and graph.py (DAG, topo sort)
  requirements/      Program/Requirement models; evaluator
  planning/          planner.py (generation) and validation.py
  scheduling/        conflict detection; generator.py (backtracking schedule builder)
  enrollment/        snapshots, sources (simulated), history, watchlist, monitor, insights
  ingest/            JSON loaders (later: DB import, catalog scrapers with permission)
  api/               FastAPI: schemas, routes, container (wiring), main (factory)
  web/index.html     temporary UI (replaced by React in Phase 4)
data/                courses.json, programs/*.json, sections/*.json
tests/               mirrors src/; conftest.py holds shared fixtures
docs/                architecture, ADRs, backlog, tech debt, data sources, learning path
```

Read [docs/architecture.md](docs/architecture.md) first, then [docs/learning-path.md](docs/learning-path.md).

## Adding a degree program

1. Copy `data/programs/comp_ba_2025.json` and edit it. Requirements are `all`, `choose` (+`count`) or `credits` (+`credits`), matching explicit `courses` and/or a `match` rule (`subject`, `min_level`, `max_level`, `attribute`).
2. Add any missing courses to `data/courses.json`.
3. Run `pytest tests/data`. The integrity tests catch unknown course IDs and prerequisite cycles.

## Contributing workflow

1. `git switch -c feature/<short-name>`. Never commit straight to `main`.
2. Make small commits using [Conventional Commits](https://www.conventionalcommits.org/): `feat(planning): ...`, `fix(api): ...`, `test: ...`, `docs: ...`.
3. Before pushing, run `ruff check . && ruff format --check . && mypy && pytest`.
4. Open a PR, read your own diff top to bottom, wait for CI to pass, then merge.
5. When you make a significant design decision, add an ADR in `docs/adr/`. When you take a shortcut, log it in `docs/tech-debt.md`.

## Data and ethics

HeelPlan never asks for, stores, or uses UNC credentials. It does not scrape authenticated systems or automate registration. See [docs/data-sources.md](docs/data-sources.md).
