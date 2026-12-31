# HeelPlan

[![CI](https://github.com/rithvickk/heelplan/actions/workflows/ci.yml/badge.svg)](https://github.com/rithvickk/heelplan/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![mypy strict](https://img.shields.io/badge/types-mypy%20strict-informational)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**A course-planning assistant for UNC Chapel Hill students.** Import your Tar Heel Tracker
PDF and HeelPlan reads your programs, courses, grades and IDEAs gen eds, matches them to
every program in the [UNC catalog](https://catalog.unc.edu/undergraduate/programs-study/),
asks for your concentration, and builds a semester-by-semester plan to graduation where you
can swap any open slot for the course you want, and shows what slips if you delay a
course. No Tracker? The demo has a made-up sample student.

### ▶ [Try the live demo](https://rithvickk.github.io/heelplan/)

The demo runs HeelPlan's real Python code in your browser with
[Pyodide](https://pyodide.org) (WebAssembly). Startup takes about 10 seconds; after that,
everything happens locally and nothing you enter leaves your device
([why it works this way](docs/adr/0005-in-browser-demo-with-pyodide.md)).

![Welcome slide of the step-by-step planner](docs/images/welcome.png)

The planner is a short walkthrough, one screen at a time: **import your Tar Heel Tracker →
choose your concentration (only if your major has them) → what you still need → choose your
electives → your plan, one tab per school year, where any course can be swapped or moved**. Your year, programs, courses and gen eds come from the Tracker;
they are one click away if something needs correcting
([why Tracker-only](docs/adr/0012-tracker-only-start.md)).

<table>
<tr>
<td width="50%"><img src="docs/images/start.png" alt="Step 1: import a Tar Heel Tracker PDF, or try a made-up sample student"></td>
<td width="50%"><img src="docs/images/focus.png" alt="Step 2: choose your concentration; the catalog's description appears under the choice"></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/needs.png" alt="Step 3: every requirement still to complete, with the courses left and a Mark done button"></td>
<td width="50%"><img src="docs/images/electives.png" alt="Step 4: for each elective requirement, choose the courses you want"></td>
</tr>
</table>

> **Not an official degree audit.** Courses and degree requirements are **imported
> automatically from the public UNC catalog and unverified**. Spring 2027 sections and
> open seats are a **snapshot** of UNC's public Class Search; waitlist history is **simulated**.
> Always confirm with your advisor and UNC's official tools.

## Features

| | Feature | How it works |
|---|---|---|
| 🗓️ | **Plan to graduation**: semesters, 120 credits, retakes, AP credit, double majors | Greedy list scheduling by prerequisite chain height, with gen eds front-loaded when that costs nothing |
| 🧭 | **Sequenced like an advisor would**: First-Year Foundations in year one, gateway courses first, 300s from sophomore year and 400s from junior year, labs with their lectures, and your math placement. Swap menus show which courses a swap would add, and flag any swap that adds a semester, with an undo | Each semester fills in priority order; plans are tried from most to least paced and the first that graduates no later wins ([ADR 0013](docs/adr/0013-progression-aware-planning.md)) |
| 🔀 | **What if I delay a course?** | Longest-path DP on the prerequisite DAG, plus a fixed-point cascade over your plan |
| 🧩 | **Schedule builder** (API only): every conflict-free combination of sections, ranked | Backtracking search, most-constrained course first, penalty scoring with explanations |
| 🎟️ | **Waitlist helper** (API only): seat status, waitlist trend, alternative sections, next steps | Time-series enrollment snapshots and rule-based advice |
| ✅ | **Plan validator** for plans you build yourself | AND/OR prerequisite trees with minimum grades |
| 📚 | **Every UNC program and course**: 198 majors, minors and concentrations, ~7,100 courses | Polite importer parses catalog.unc.edu into JSON ([ADR 0006](docs/adr/0006-import-unc-catalog.md)) |
| 📄 | **Import your Tar Heel Tracker**: programs, courses, grades, in-progress courses, gen eds and credits from the PDF | pdf.js extracts the text in the browser (the PDF is never uploaded); a pure-Python parser maps it onto the catalog ([ADR 0007](docs/adr/0007-tar-heel-tracker-import.md)) |
| 🎓 | **Full IDEAs in Action gen eds**: first-year foundations, focus capacities, reflection and integration, FAD | Catalog gen-ed codes, a checklist for anything finished another way, and "Mark done" for rules HeelPlan can't check |
| 🗓️ | **Your graduation goal**: pick when you want to finish; if the plan can't make it, HeelPlan finds the lightest credit load that does | The planner re-plans at heavier loads up to 18 credits and offers the fix as one button ([ADR 0008](docs/adr/0008-graduation-goal.md)) |
| 💡 | **Course ideas for every open slot**: gen eds, electives and fillers come with real courses you could take, best double-dippers first, each with a Rate My Professors search and catalog link | The planner ranks takeable courses per slot ([ADR 0009](docs/adr/0009-course-ideas-and-rmp-links.md)) |
| 🗓️ | **Real Spring 2027 sections**: every course's sections, times and open seats from UNC's public Class Search, shown with course ideas | A polite importer that never reads what UNC chose not to publish ([ADR 0010](docs/adr/0010-public-class-search.md)) |
| 🎯 | **Concentrations and your own picks**: choose your concentration, track or pathway (34 majors, 175 options), then choose your electives and move any course to the semester you want; a pathway that can cover your electives narrows them to its own courses | Hand-reviewed spec of every catalog table; the planner schedules your picks first ([ADR 0011](docs/adr/0011-concentrations-and-course-picks.md)) |
| ☑️ | **No typing**: everything starts from the Tracker; the rest is tap-to-choose pills and drop-downs | Requirement course lists served by `GET /programs`; hash routing so the browser's Back button moves between steps |

![Your plan: a tab per school year, each course with a Swap or Move menu, colour-coded by what it counts for](docs/images/plan.png)

## Engineering highlights

- **Framework-free domain core.** Planning, prerequisites, and scheduling are plain Python
  with no FastAPI or database imports, so all ~200 tests run in a few seconds
  ([architecture](docs/architecture.md), [ADR 0001](docs/adr/0001-modular-monolith-framework-free-domain.md)).
- **Prerequisites are expression trees** (`AllOf` / `AnyOf` / `CourseReq` with minimum grades),
  and the dependency graph is derived from them ([ADR 0002](docs/adr/0002-prerequisites-as-expression-trees.md)).
- **Algorithms:** Kahn's topological sort, cycle detection with three-color DFS, longest
  paths in a DAG, greedy list scheduling, backtracking with pruning, and a top-k heap.
- **Typed API contract.** Pydantic schemas validate everything at the edge, and OpenAPI
  docs are generated at `/docs`.
- **Serverless live demo.** The same FastAPI route functions run in the browser through
  a small adapter, with a test that checks the adapter against the real API, and the
  demo deploys to GitHub Pages on every push.
- **Quality gates in CI.** Ruff lint and format, `mypy --strict`, and pytest on
  Python 3.12 and 3.14, plus a Docker build and smoke test on every pull request.
- **Responsible data use.** No credentials, no scraping of authenticated systems, nothing
  a publisher chose to hide (UNC's unpublished instructor names stay unread), and waitlist
  data stays simulated until access is authorized ([data sources](docs/data-sources.md)).

## Roadmap

PostgreSQL persistence, user accounts with saved plans, a React + TypeScript frontend,
and verified catalog data. See [docs/backlog.md](docs/backlog.md).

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

To build the in-browser demo locally: `python scripts/build_site.py`, then
`python -m http.server -d _site` and open <http://localhost:8000>.

CI (`.github/workflows/ci.yml`) runs lint, format check, mypy, and tests on Python 3.12 and 3.14,
then builds the Docker image and smoke-tests `/health`, on every push and pull request.

## Project layout

```
src/heelplan/
  common.py          Grade, Term, course-ID helpers shared by everything
  catalog/           Course, Section, MeetingTime; Catalog repository; search
  prerequisites/     expressions.py (AND/OR trees) and graph.py (DAG, topo sort)
  requirements/      Program/Requirement models; evaluator
  planning/          planner.py (generation), validation.py, impact.py (what-if delays)
  scheduling/        conflict detection; generator.py (backtracking schedule builder)
  enrollment/        snapshots, sources (simulated), history, watchlist, monitor, insights
  ingest/            JSON loaders; unc_catalog.py parses catalog.unc.edu pages
  api/               FastAPI: schemas, routes, container (wiring), main (factory)
  web/index.html     dependency-free web UI (React planned in Phase 4)
data/                courses.json, programs/*.json, sections/*.json
tests/               mirrors src/; conftest.py holds shared fixtures
docs/                architecture, ADRs, backlog, tech debt, data sources, learning path
```

Read [docs/architecture.md](docs/architecture.md) first, then [docs/learning-path.md](docs/learning-path.md).

## Refreshing catalog data

```powershell
python scripts/fetch_unc_catalog.py    # polite, cached download of public catalog pages
python scripts/import_unc_catalog.py   # parse + rewrite data/courses.json and data/programs/
pytest tests/data                      # integrity checks on the result
```

## Adding a degree program by hand

1. Copy any file in `data/programs/` and edit it. Requirements are `all`, `choose` (+`count`) or `credits` (+`credits`), matching explicit `courses` and/or a `match` rule (`subject`, `min_level`, `max_level`, `attribute`).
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

## License

[MIT](LICENSE)
