# Project memory

## Product intent & audience

- Monorepo with two components: a Python assistant package (root) and a web dashboard app (in `frontend/`).
- Audience appears to be the user themselves (developer/self-hosted usage). The Python assistant includes memory features backed by a fast native extension, connector integrations (Oura, Spotify, Strava, Google Tasks), an optional local AI engine (e.g. Gemma model weights, or Ollama), and skills/dataset subsystems.

## Brand personality & voice

- No brand or voice direction expressed yet.

## Visual design & UX direction

- No design preferences inferred; dashboard styling exists in `frontend` but user has not stated direction.

## Decisions, constraints & rationale

- Frontend build must be run from inside `frontend/` — installing/building from repo root fails. Treat this as the standard build path.
- Full test suite has been run: **10,724 passed, 16 failed, 176 skipped (~5 min)**. All 16 failures are environment-dependent, not code bugs: 4 connector tests need real account credentials; 4 engine tests need Gemma weights from Kaggle; 3 dataset tests need live Hugging Face Hub downloads; 4 skills tests need a running local AI engine (e.g. Ollama, not installed).
- Test helper scripts originally lacked execute permission; chmod +x fixed that test group (22 passing).
- Environment caveat: re-syncing the Python environment removes the native extension; it must be rebuilt with maturin or memory features report "backend unavailable".
- Credentials/connectors are external dependencies requiring secure user-provided secrets — never store them in memory.

## Open questions & assumptions

- Dashboard has now been compiled and verified via server (home page + health check respond); deeper UX review not yet done.
- Python assistant's end-user purpose and feature priorities still not clarified by the user.
- No deployment target, stack preferences, or design constraints stated yet.