# ADR 0004: React + Vite SPA instead of Next.js (proposed)

- **Status:** Proposed (to decide at the start of Phase 4)
- **Date:** 2026-12-16

## Context
FastAPI already serves the API. Next.js adds server-side rendering and its own server
runtime, which would duplicate backend responsibilities.

## Proposal
Use React + TypeScript built with Vite as a static single-page app that calls the API.

## Alternatives
- **Next.js.** Worth it for SEO or server rendering, which a logged-in planning tool mostly doesn't need.
- **Server-rendered templates (Jinja + htmx).** Simpler, but doesn't build the React/TS skills you want to learn.

## Revisit if
Public, SEO-relevant pages (e.g. a course catalog indexed by Google) become a priority.
