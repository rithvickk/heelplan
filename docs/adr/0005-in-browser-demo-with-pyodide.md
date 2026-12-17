# ADR 0005: Public demo runs in the browser with Pyodide, hosted on GitHub Pages

**Status:** accepted (2026-12)

## Context
HeelPlan needs a public link people can try. A normal deployment needs a server host
(Render, Fly.io, ...), an account, and either a paid plan or a free tier that sleeps.
All demo data is static (sample catalog, simulated enrollment), and nothing is saved
per user yet.

## Decision
Publish a static site to GitHub Pages that runs the real Python code in the visitor's
browser with Pyodide (CPython compiled to WebAssembly). `api/browser.py` routes the web
UI's requests to the same FastAPI route functions, so validation and output are
identical. `tests/api/test_browser.py` compares it with the real API.

## Consequences
- Free, always on, no server to run or secure. Deploys on every push to `main`.
- First visit downloads Python + Pydantic + FastAPI (a few MB, about 10 seconds).
- Only works while there's no shared state. Once accounts and saved plans exist (Phase 3),
  the demo needs a real backend, and this ADR should be superseded.
- The browser adapter lists routes by hand; a new endpoint the UI uses must be added there
  (the parity test fails if a listed route drifts from the real API).
