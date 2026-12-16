# Learning path: how to work in HeelPlan and grow as an engineer

v0.1 was scaffolded for you. That's a head start, not the finish line. Your
goal is to reach the point where you could have written every line yourself, and
can extend any of it confidently. Here's how.

---

## Part 1: Own the code that exists (weeks 1-3)

### Step 1: Run it and poke it (day 1)
- Follow the README quick start. Build a plan in the UI as yourself.
- Open `/docs` and call every endpoint from the browser.
- Run `pytest -v` and read the test *names*: they're a spec of what the system does.

### Step 2: Read in dependency order (bottom-up)
Read each file fully. After each one, write 2-3 sentences in your own notes
explaining what it does and *why it's designed that way*.

1. `common.py`: why are course numbers strings? Why `total_ordering`?
2. `prerequisites/expressions.py`: trace `is_satisfied` by hand on the docstring example.
3. `catalog/models.py`, `catalog/catalog.py`, `catalog/search.py`
4. `prerequisites/graph.py`: draw the COMP graph on paper and run Kahn's algorithm by hand.
5. `requirements/models.py` and `evaluator.py`
6. `planning/planner.py`: the big one. Read it with `tests/planning/test_planner.py` open.
7. `enrollment/*`: models → sources → history → watchlist → monitor → insights
8. `api/*`: schemas → container → routes → main

### Step 3: Prove you understand it: the "delete and rebuild" drill
This is the most valuable exercise here. For each target below:
1. Create a branch. Delete the function body (leave the signature and docstring).
2. Run its tests and watch them fail.
3. Re-implement it **without looking**. Use the tests as your spec.
4. Compare with the original (`git diff`). Is yours better or worse, and why?

| Target | Concepts you'll learn |
|---|---|
| `catalog/search.py` (all functions) | pure functions, list comprehensions |
| `expressions.is_satisfied`, `unmet` | recursion on trees, pattern matching |
| `expressions.courses_to_satisfy` | recursion + greedy choice |
| `graph.topological_order` | Kahn's algorithm, heaps, in-degrees |
| `graph.find_cycle` | DFS with three colors |
| `graph.chain_heights` | dynamic programming on a DAG |
| `evaluator._evaluate_requirement` | business rules, ordering effects |
| `history.detect_changes` | state transitions, edge cases |
| `NotificationDispatcher.dispatch` | idempotency, retries, failure handling |

### Step 4: Explain-back checkpoints
You should be able to answer these out loud without notes. If you can't, re-read.
- Why can't prerequisites be stored as simple graph edges?
- What does `restrict_to` do in `DependencyGraph.from_courses`, and why does the planner need it?
- Why does the planner pick courses by "chain height" first? Give an example where that matters.
- Why is a dedupe key only recorded *after* a successful send?
- Why does `domain` code never import FastAPI? What would break if it did?
- What does `object.__setattr__` do in a frozen dataclass, and why is it safe there?
- What is `app.state.container`, and why don't routes construct the planner themselves?

---

## Part 2: Build new features yourself (with hints, not answers)

Each milestone: branch → tests first (or alongside) → implement → `ruff`/`mypy`/`pytest` → PR → self-review → merge.

### Milestone A: "What if I delay this course?" (algorithms) ✅ built in PR #2
**Now a study + rebuild exercise.** Read `planning/impact.py` and `DependencyGraph.longest_distances_from`.
- Explain why the *longest* path (not the shortest) is the number of semesters a course must wait.
- Explain why `delay_in_plan` skips courses that were already invalid (`was_valid`). Write the
  input that would loop forever without it.
- Delete-and-rebuild: `longest_distances_from` (DP on a DAG) and the fixed-point loop in `delay_in_plan`.
- Stretch you still own: let the student delay *several* courses at once, or delay by N terms.

### Milestone B: Better gen-ed placement (product + heuristics) ✅ built in PR #4
**Now a study + rebuild exercise.** Read `_schedule_and_fill`, `_Attempt.quality`, and `_no_worse`
in `planning/planner.py`. Answer: why compare against the plain plan instead of just always
reserving slots? Why is "last *required* course" part of the quality check? Then look at the
CS B.A. + BSBA double major: front-loading falls back to the plain plan there. Design a
smarter reservation (e.g. only in semesters with slack) that still front-loads it. That's yours.

The original brief: the planner left gen-ed placeholders for the final semesters (see the CS
B.S. plan). Real advisors front-load them.
- Hint: placeholders go to the lightest semester (`_place`). What if gen eds were reserved
  slots *before* courses get scheduled? What breaks?
- Write a test that fails today: "no gen-ed placeholder lands after year 2 for a first-year".

### Milestone C: Schedule generator (backtracking) ✅ built in PR #3
**Now a study + rebuild exercise.** Read `scheduling/generator.py` with its tests open, then
delete `_Search.run` and `score` and rebuild them from the tests. The original brief is below.
Stretches you still own: linked lecture/lab sections, walking time between buildings, and a
"lock this section" option.

**Original goal:** given required courses for one term, generate all conflict-free section combinations, ranked.
- Pseudocode:
  ```
  def search(i, chosen):
      if i == len(courses): yield chosen; return
      for section in sections_of(courses[i]):
          if fits_schedule(section, chosen):
              yield from search(i + 1, chosen + [section])
  ```
- Then rank by preferences: no classes before 10am, free Fridays, preferred instructors.
- Then prune: order courses by fewest sections first. Why does that speed things up?
- Put it in `scheduling/generator.py`, keep it framework-free, and test it with fixture sections.

### Milestone D: Phase 2, PostgreSQL (databases, ~3 weeks)
Learn first: tables, primary/foreign keys, joins, indexes, normalization (1NF-3NF), transactions.
- Draw an ERD: `courses`, `course_gen_eds`, `sections`, `meetings`, `programs`,
  `requirements`, `enrollment_snapshots`, `users`, `plans`, `plan_items`, `watches`.
- Question to answer in an ADR: how do you store a prerequisite *tree* in SQL? (Options: JSONB
  column, adjacency-list table, or both. Each has trade-offs.)
- Run Postgres in Docker (`docker run postgres:16`). Then SQLAlchemy models, then Alembic migrations.
- Write `SqlCatalog` with the same methods as `Catalog`. The planner should work unchanged. That's the payoff of the repository pattern.
- Practice: write 10 raw SQL queries by hand (e.g. "sections of COMP courses with open seats, by time").

### Milestone E: Phase 3, auth (security, ~2 weeks)
- Learn: hashing vs encryption, why bcrypt/argon2, sessions vs JWTs, CSRF, authorization vs authentication.
- Use a maintained library (e.g. `pwdlib` / `passlib` for hashing). **Never write your own crypto.**
- Remove `user_id` from `WatchIn`. The user comes from the token. Add a test proving user A can't read user B's plans.

### Milestone F: Phase 4, React + TypeScript (~4+ weeks)
- Learn JS → TS → React (components, props, state, effects) before touching the app.
- Rebuild `web/index.html` as a Vite app in `frontend/`. Start with the catalog search page.
- Generate TS types from `/openapi.json` so frontend and backend can't drift apart.

### Later phases
Phase 6 (Celery/Redis: wrap `poll_once` in a task), Phase 7 (Docker, deploy, logs, monitoring),
Phase 8 (analytics on *real* data). The backlog has details.

---

## Part 3: Habits that make you a strong startup engineer

1. **Read error messages fully, bottom-up.** The last line says what broke; the traceback says where. Form a hypothesis *before* changing code.
2. **Reproduce, then fix.** Write a failing test that captures the bug, then make it pass. Every bug fixed this way never comes back.
3. **Use the debugger.** Set a breakpoint in VS Code inside `DegreePlanner.generate` and step through a real plan. Watching `selection` grow teaches more than reading.
4. **Read docs before searching for answers.** FastAPI, Pydantic, SQLAlchemy, and Python's own docs are excellent. Search engines and AI come second.
5. **Small PRs.** If a PR touches more than ~300 lines, split it. Small changes are easier to review, revert, and understand.
6. **Write down decisions.** ADRs for architecture, tech-debt.md for shortcuts. Future-you is a teammate who has forgotten everything.
7. **Ask "how will I know it works?"** before writing code. That answer is your test.
8. **Talk to users.** Show the planner to five CS/business friends. Watch them use it without helping. Their confusion is your roadmap.
9. **Measure before optimizing.** The planner runs in milliseconds. Don't optimize it; optimize what users complain about.
10. **Practice DSA through the project.** Every algorithm here (trees, DFS, topological sort, DP on DAGs, backtracking, greedy) is a LeetCode pattern. Solve 2-3 related problems each time you touch one: course schedule I/II (207/210), alien dictionary, combination sum, merge intervals.

## How to use your AI mentor well
- Ask for **hints and reviews**, not finished code: "Review my `search()` for correctness and edge cases."
- Paste the **full error + what you expected + what you tried.**
- After getting an explanation, close it and re-explain it in your own words.
- When you do ask for a full implementation, follow it with the delete-and-rebuild drill.
