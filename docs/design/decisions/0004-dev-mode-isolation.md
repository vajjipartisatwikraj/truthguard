# 0004: Dev Mode is read-only and removable

Status: Accepted  
Date: 2026-12-06  
Decided by: Project owner

## Context
Reviewers need to see how a question, an upload, an escalation or a rule change moved through the system, step by step, and to see the document graph. It must not affect the product and must be removable for production.

## Decision
- Backend: `truthguard/devtools/` (trace store in its own file `data/dev_traces.db`, GET-only router under `/api/dev`, pipeline catalog, graph reader). `api.main.create_app` imports it in one place, behind `DEV_MODE=1`. The product services only know a `Tracer` interface with a no-op default (`api/services/tracing.py`) and call `tracer.record(...)`.
- Frontend: `frontend/src/dev-mode/`, lazy-loaded from `App.tsx` and compiled in only when the build sets `VITE_DEV_MODE=1`. The navbar button appears only in such builds and when the API reports `dev_mode`.
- `tests/test_dev_isolation.py` fails if any other product file imports dev code.
- To remove Dev Mode: delete the two folders, the `if settings.dev_mode:` block in `api/main.py`, and the `DevMode` lines in `App.tsx` and the navbar button.

## Consequences
- The production bundle contains no Dev Mode code (checked: no `dev-mode` chunk without the flag).
- Workflows are recorded when they finish; there is no live streaming.
