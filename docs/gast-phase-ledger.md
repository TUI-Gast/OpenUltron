# Gast Project Phase Ledger

Last verified: 2027-01-02 (Europe/Copenhagen)

## Repository and safety boundary

- Repository: `TUI-Gast/Gast` (formerly `TUI-Gast/OpenUltron`; the old URL redirects)
- Default branch: `main` (read-only for this workflow)
- Active authorized feature branch: `feat/gast-universal-device-control`
- Core-infrastructure changes were committed only to the feature branch.
- PR #34 and PR #33 remain open/draft/unmerged.
- No production deployment, Render environment change, merge, or paid service action was performed.

## Core infrastructure — implementation status

| Work item | Status | Evidence / remaining work |
|---|---|---|
| Supabase Auth | Existing implementation; live account test pending | Desktop account panel supports email/password sign-up, sign-in, refresh and sign-out. Gast OAuth consent validates sessions against Supabase `/auth/v1/user`. The project currently has zero Auth users, so a real sign-up/sign-in test has not yet been performed. |
| Automatic profile provisioning | Implemented; metadata verified | An `auth.users` insert trigger creates a minimal `public.profiles` row. Its function is owned by `postgres`, uses `SECURITY DEFINER` with an empty search path, and cannot be executed directly by `anon` or `authenticated`. Authenticated users cannot insert profiles directly. |
| Durable PostgreSQL | Database schema created | Supabase project `openultron` (`loskamhgxjmtxsblreqd`), PostgreSQL 17, EU Central. Added private `gast_bridge` schema with durable OAuth clients, requests, authorization codes and token tables. |
| User-owned data | Schema created | Added `public.profiles`, `public.conversations`, and `public.messages`; messages use a composite foreign key to ensure their conversation belongs to the same user. |
| RLS and grants | Configured and inspected | RLS enabled on `profiles`, `conversations`, `messages`, and existing `user_provider_credentials`. Policies scope rows to `auth.uid()`; client message inserts are restricted to role `user`. Anonymous table access is revoked. |
| Private OAuth storage | Configured and inspected | `anon` and `authenticated` have no usage on `gast_bridge`; raw access/refresh tokens are not stored, only hashes. |
| Database verification | Passed schema, transaction and privilege checks | Confirmed table definitions, RLS states, policies, private-schema grants and profile-trigger privileges. A transactional insert/read/update/delete smoke test against OAuth client/request tables returned one row for each, then rolled back; a follow-up query confirmed zero test rows remained. Supabase security/performance/health checks completed; no warning-or-higher findings. |
| Live backend connection | Blocked on secret configuration | The bridge requires `GAST_BRIDGE_DATABASE_URL` on hosted Render. The database schema is ready, but the backend connection string and required Supabase environment variables have not been verified on the Render feature service. Do not put database credentials in chat or source code. |
| App-level conversation sync | Not implemented yet | Database tables are ready; the current chat UI still needs to read/write conversations and messages through authenticated Supabase requests or a trusted backend API. |

## Database migrations applied

- `20270101082716_gast_bridge_durable_oauth_store`
- `20270101082740_gast_bridge_foreign_key_indexes`
- `20270101082838_gast_user_data_and_rls`
- `20270101083200_gast_auth_profile_creation`

These migration files and the updated setup guide are committed on `feat/gast-universal-device-control`. Existing `user_provider_credentials` migration remains unchanged.

## CI status

For feature-branch commit `34eb665e368c9ed2452fb400e07331931c3f1772`:
- [Frontend CI](https://github.com/TUI-Gast/OpenUltron/actions/runs/53113655922) — **passed**.
- [Gast MCP Connector Tests](https://github.com/TUI-Gast/OpenUltron/actions/runs/53113655884) — **failed at lint before regression tests**. Ruff reported 90 existing E501/E402 findings in `src/ultron/server/gast_bridge_oauth.py` and `tests/server/test_gast_bridge_oauth.py`; the connector test step was skipped. No changes were made to those files in this infrastructure task.
- [Ronja Brain controlled experiments](https://github.com/TUI-Gast/OpenUltron/actions/runs/53113655998) — **failed before tests** because the workflow references missing `tests/learning/test_ronja_brain.py` (pytest exit code 4).
- [Deploy Documentation](https://github.com/TUI-Gast/OpenUltron/actions/runs/53113655901), [CI](https://github.com/TUI-Gast/OpenUltron/actions/runs/53113655946), [Docker validation](https://github.com/TUI-Gast/OpenUltron/actions/runs/53113655916), and [Desktop Build & Release](https://github.com/TUI-Gast/OpenUltron/actions/runs/53113655911) were still running/pending at last check.

Do not claim the connector or full CI passed. Fix lint and workflow-path issues separately without weakening checks.

## Required hosted backend configuration

The Render feature backend must receive the following values through its secret environment-variable settings:

- `GAST_BRIDGE_DATABASE_URL`: Supabase PostgreSQL direct or session-mode pooler connection string with SSL.
- `SUPABASE_URL`: `https://loskamhgxjmtxsblreqd.supabase.co`.
- `SUPABASE_ANON_KEY`: the Supabase publishable key (legacy variable name; do not use a service-role/secret key).

The Render workspace was not selected in this run, so no Render environment variables were inspected or changed. The user must add the database URL privately in Render; never paste it into chat.

## Previous Gast work and constraints

- Gemini retry/fallback focused workflow passed previously on isolated verification commit `9ccc83f59da4c082f20e8a7246c79557b60a6684`.
- Full repository dependency security audits previously failed on locked Python and Rust dependency advisories; do not suppress advisories or weaken the audit.
- Live Gemini/provider fallback remains unverified.
- Keep `main`, production, PR #34 and PR #33 untouched. Do not spend money or expose credentials.

## Next unfinished tasks

1. Confirm the Render workspace and inspect the feature backend's configured branch before changing any environment settings.
2. Configure the feature backend with `GAST_BRIDGE_DATABASE_URL`, `SUPABASE_URL`, and `SUPABASE_ANON_KEY` without exposing secrets in chat or source code.
3. Verify OAuth client registration persists across backend restarts.
4. Create two test Auth accounts and verify cross-user isolation for profiles, conversations and messages.
5. Connect Gast's chat UI to the new durable conversation/message tables.
6. Fix the existing connector lint and workflow test-path failures, then rerun the focused tests.


## 2027-01-02 session handover — Phase 1 Gemini verification

### Repository and branch safety
- Canonical repository is now `TUI-Gast/Gast`; the former URL `TUI-Gast/OpenUltron` redirects to it.
- Authorized branch: `feat/gast-universal-device-control`, head at session start: `3917717f7bcef379926712f696e3b57618e02cd1`.
- PR #33 (Universal Device Control) and PR #34 (Gemini resilience/fallback) are open, draft, and unmerged. PR #34's head is the authorized feature branch. No main/production changes or deployment actions were made in this session.

### Gemini 429/503 resilience — code and CI evidence
- `src/ultron/engine/cloud.py` contains bounded retry handling for Gemini 429/503: at most three attempts with 0.5s and 1.0s waits.
- Standard generation and the basic streaming path retry transient failures, then try only alternate providers whose clients are already configured. A fallback is accepted only after it returns a completion; otherwise Gast returns a user-facing temporary-unavailability error.
- `tests/engine/test_gemini_resilience.py` covers transient detection, non-transient errors, three-attempt retry behavior, configured OpenAI fallback, no-backup behavior, streaming fallback, and refusal to switch provider after partial streamed output.
- Focused GitHub Actions workflow `Gast Gemini Resilience Tests` passed on verification commit `9ccc83f59da4c082f20e8a7246c79557b60a6684` (push run 53050902135 and PR run 53050919959). The comparison against feature head `3917717f7bcef379926712f696e3b57618e02cd1` showed the only file difference was the added CI workflow. This is unit/regression evidence, not proof of a live Gemini response.
- Open review item: `CloudEngine.stream_full()` dispatches Gemini directly to `_stream_full_google()`; the current retry/fallback wrappers and tests cover `generate()` and `stream()`, not this full tool-call streaming path. Add targeted coverage and safe handling before declaring all streaming paths complete.

### Live feature backend — blocked, not verified
- Render service `gast-feature-backend` (`srv-dcrcg3v40ujc73bvp3vg`) is configured to track `feat/gast-universal-device-control`, uses the free plan, and starts the cloud engine with model `gemini-2.5-flash`. Its build installs the Google inference extra.
- Render's service-level environment-variable name listing includes `OPENJARVIS_API_KEY`, `OPENJARVIS_HOME`, `OPENJARVIS_PHONE_KEY`, `OPENJARVIS_PHONE_LINK_DISABLED`, `SUPABASE_URL`, and `SUPABASE_ANON_KEY`, but does not list `GEMINI_API_KEY`, `GOOGLE_API_KEY`, or alternate-provider key names. The listing omits variables inherited from linked environment groups, so those groups must be checked privately before concluding no provider key exists.
- Render application/request logs returned no records for 2027-01-02 01:30–01:58 UTC. The public health URL could not be fetched through the available web reader. No authenticated inference request was made because the provider key value is not available to the agent and must not be copied into chat.
- **Phase 1 task 1.2 remains incomplete:** no real response from `gemini-2.5-flash` has been verified, and no configured backup provider has been confirmed. Do not mark Phase 1 complete or advance the roadmap.

### PR #13 and PR #10 tracking
- PR #13 remains open/draft/unmerged. Its independent validation PR #16 has a successful run (run 52710997045): dependency install, frontend build, and automatic-learning tests all passed. This is separate CI evidence; PR #13's own description still says its tests were not run in that environment.
- PR #10 remains open/draft/unmerged. At its head commit `f12f80b2d4df8ffc5d9a16990a2667cabbf0c57d`, the Windows ARM64 desktop validation passed, while frontend npm audit and Python/Rust dependency advisory checks failed. The Python audit specifically reported `pyarrow==23.0.1` / `GHSA-9v8h-qqgm-4m35`.
- On the later Universal Device Control head `3917717f7bcef379926712f696e3b57618e02cd1`, the Windows ARM64 job failed at the backend verification step because `uv.lock` needed updating while `--locked` was supplied; the native ARM64 installer steps were skipped. The Python/Rust dependency audits also remain failing. Treat this as a lockfile consistency blocker, not evidence of an ARM64 hardware incompatibility.
- The latest Gast MCP connector workflow failed at Ruff lint with 90 E501/E402 findings; formatting and connector regression-test steps were skipped. Do not weaken lint or security gates.

### Browser/local-training separation
- Preserve the existing separation: browser conversation-learning queue remains local and consent-gated; training does not run inside chat requests; no cloud upload or automatic adapter promotion. The desktop/local worker and reviewed, versioned training workflow remain separate work.

### Exact next task
1. The user must privately inspect the Render service's linked environment groups and confirm whether a Gemini provider key is configured. If absent, add `GEMINI_API_KEY` or `GOOGLE_API_KEY` directly in the Render Dashboard for `gast-feature-backend`; never paste the secret into chat or commit it.
2. Once the key is configured, perform one authenticated live request to `gemini-2.5-flash` against the isolated feature backend and record only sanitized status/model/result evidence. Check configured backup keys only if they already exist.
3. Add retry/fallback tests for `stream_full()`, then rerun the focused Gemini workflow. Only after live communication is verified may Phase 1 be completed and the next roadmap item started.
