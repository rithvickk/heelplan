# ADR 0001: Modular monolith with a framework-free domain

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
HeelPlan has one developer, no users yet, and many features (catalog, planner, scheduler,
monitoring). We need fast iteration, easy testing, and room to grow.

## Decision
Build one deployable application split into modules (`catalog`, `planning`, `enrollment`, ...).
Domain modules are plain Python (dataclasses, enums, functions) and import no web,
validation, or database frameworks. Only `api/` knows about FastAPI and Pydantic.

## Alternatives considered
- **Microservices.** These give independent scaling and deploys, but bring network calls, distributed failures, and ops overhead with no benefit at our scale.
- **Framework-everywhere** (Pydantic models or SQLAlchemy models used as domain objects). This means less code at first, but business logic becomes untestable without a DB, and the frameworks leak everywhere.

## Consequences
- We write small mapping code (`schemas.py` `from_domain`, and later ORM ↔ domain).
- Domain tests are fast and need no infrastructure.
- Any module could be extracted into a service later, because the boundaries already exist.
