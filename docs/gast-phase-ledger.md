# Gast Project Phase Ledger

Last verified: 2027-01-01 (Europe/Copenhagen)

## Repository and safety boundary

- Repository: `TUI-Gast/OpenUltron`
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
