# Project memory

## Product intent & audience

- Existing monorepo with two components: a Python assistant package (root) and a web dashboard app (in `frontend/`).
- User goal is to build/run the whole system; audience appears to be the user themselves (developer/self-hosted usage). Intent beyond that not yet clarified.

## Brand personality & voice

- No brand or voice direction expressed yet.

## Visual design & UX direction

- No design direction expressed yet; dashboard styling exists in `frontend` but no preferences inferred.

## Decisions, constraints & rationale

- Frontend build must be run from inside `frontend/` — installing/building from repo root fails. Treat this as the standard build path.
- Python side is built/validated via package install + import check; smoke tests used as quick verification.
- Baseline verified: frontend compiles, Python package installs and imports, 85 initial tests pass.

## Open questions & assumptions

- Full test suite (thousands of tests) not yet run — awaiting user choice.
- Dashboard not yet launched/run locally.
- Python assistant's end-user purpose and feature scope unknown.
- No deployment target, stack preferences, or design constraints stated yet.