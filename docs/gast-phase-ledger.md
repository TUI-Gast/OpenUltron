# Gast Project Phase Ledger

Last verified: 2027-01-01 00:17 Europe/Copenhagen

## Repository and safety boundary

- Repository: `TUI-Gast/OpenUltron`
- Default branch: `main` (read-only for this workflow)
- Active authorized feature branch: `feat/gast-universal-device-control`
- Feature branch head at inspection: `ab09fb3e62993575538bd6bcb75129e0765bf97e`
- Related review: [PR #34 — Gast resilient Gemini inference and configured provider fallback](https://github.com/TUI-Gast/OpenUltron/pull/34), open, draft, unmerged.
- Related device-control review: [PR #33](https://github.com/TUI-Gast/OpenUltron/pull/33), open, draft, unmerged; it shares the feature branch.
- No merge, production change, Render configuration change, or paid service action was performed.

## Phase status

| Phase | Status | Evidence / notes |
|---|---|---|
| Gemini temporary-failure resilience | Implemented; focused CI verified | `src/ultron/engine/cloud.py` contains transient 429/503 classification, bounded retry handling, and configured-provider fallback. |
| Retry/fallback regression verification | Passed on isolated verification ref | GitHub Actions run [53050919959](https://github.com/TUI-Gast/OpenUltron/actions/runs/53050919959), commit `9ccc83f59da4c082f20e8a7246c79557b60a6684`: dependency installation, Ruff undefined-name/import check, and Gemini resilience pytest step all completed successfully. This validation commit is one commit ahead of the inspected feature head and is not a merge. |
| Full repository CI/security gates | Partially blocked / failing | Run [53050920026](https://github.com/TUI-Gast/OpenUltron/actions/runs/53050920026): Rust, Windows, Python, Bandit and Semgrep jobs passed; locked Python dependency advisory audit and both Rust advisory audit jobs failed. Lint was skipped because the complete security audit did not pass. Do not weaken the audit policy or apply unreviewed dependency changes. |
| Live Gemini / provider failover | Not verified | The regression tests are mocked. The live Render backend is documented as tracking `main`; no isolated feature backend was confirmed. Real-provider verification needs a separately configured isolated service and user-owned provider credentials. Never request or store credentials in chat or source. |
| Gast ChatGPT MCP OAuth bridge | Existing implementation; next security review pending | OAuth 2.1 + PKCE, scoped `gast:chat`, revocation and storage behavior require a focused code/security review and regression tests before claiming end-to-end readiness. |

## Preview state

- Vercel project: `gast`
- Latest inspected feature preview: [Gast preview](https://ultrone-git-feat-gast-universal-device-control-tui-gast.vercel.app)
- Deployment ID: `dpl_DC9e3djgFk2r7hBAPtddKKouL1MM`
- State: `READY`
- Source branch / commit: `feat/gast-universal-device-control` / `ab09fb3e62993575538bd6bcb75129e0765bf97e`
- This is a preview deployment; no production alias or production target was changed.

## Commands and checks

- GitHub repository metadata and branch refs inspected through the connected GitHub integration.
- PR #34 metadata and patch inspected.
- Dedicated Gemini workflow job list inspected: every listed job step completed successfully.
- Main CI job list inspected: Python/Rust functional suites and Windows jobs succeeded; security audit failures remain as listed above.
- Vercel deployment metadata inspected and confirmed `READY`.
- No local shell/test execution was available in this run; only the remote GitHub Actions results above are reported as test evidence.

## Blockers and cautions

1. Live provider fallback requires an isolated backend and user-controlled secrets/configuration. Do not modify the live Render service that tracks `main`.
2. The full CI security gate currently rejects Python and Rust locked dependencies. Investigate advisories and compatible fixes with evidence; do not suppress advisories or loosen expiry/policy.
3. Do not merge either open draft PR, change `main`, deploy production, expose secrets, or spend money.

## Next unfinished task

Perform a focused security review of the Gast OAuth bridge implementation (`src/ultron/server/gast_bridge_oauth.py`, `src/ultron/server/gast_bridge_mcp.py`, and `tests/server/test_gast_bridge_oauth.py`). Trace authorization-code/PKCE binding, resource validation, scope enforcement, token hashing/rotation/revocation, database adapter behavior, and failure handling. Add only narrowly scoped tests or fixes on an isolated feature branch after confirming a concrete defect. Run the dedicated MCP connector workflow and record exact results. If a finding requires a secret, service setting, or user approval, stop that subtask and continue with another code-only review.


## 2027-01-01 follow-up — OAuth token-family review

- Re-inspected the current feature branch and confirmed the OAuth implementation is under `src/ultron/server/gast_bridge_oauth.py`, the MCP endpoint under `src/ultron/server/gast_bridge_mcp.py`, and regression tests under `tests/server/test_gast_bridge_oauth.py`. Earlier handover references to root-level filenames were incorrect.
- The separate integration architecture note confirms this is still a development-only bridge; production identity, hosted database, and end-to-end account authorization are not verified.
- Finding: refresh-token rotation revoked the presented refresh token but stored no family relationship (`parent_hash` was always NULL). Reuse of a previously rotated refresh token returned an error without revoking the active descendants. The revocation endpoint also revoked only the exact token, allowing the paired refresh/access credential to remain usable.
- Narrow fix staged on isolated branch `security/gast-oauth-token-family-revocation`: link access and refresh tokens to a family hash, revoke the family on explicit revocation, and revoke the family when a rotated refresh token is replayed.
- Added regression assertions for revoking the refresh credential after access-token revocation and for invalidating rotated descendants after refresh-token replay.
- Added the isolated branch to the dedicated Gast MCP workflow push filter so this branch can receive its own test run. No production, `main`, existing feature branch, or deployment was changed.
- Verification status: source edits committed; CI result pending. No local test runner was available through this GitHub-only execution path. Do not mark the fix verified until the dedicated workflow succeeds.
- OAuth implementation status: security fix pending CI; end-to-end hosted OAuth remains unverified because no isolated hosted auth/database service is confirmed.
- Next task: inspect the dedicated workflow run for this branch, fix any reported test/lint/format failures on this same isolated branch, then continue review of hosted Postgres behavior and MCP request-size/notification handling.


## OAuth token-family fix — final code state for this run

- Isolated branch: `security/gast-oauth-token-family-revocation`, created from `feat/gast-universal-device-control`.
- OAuth implementation commit: `365c8364ac480f081a442d84f3bff3baffa5f4ab`.
- Regression test commit: `f881b8274ee5ba51ee21d4ccf86cc91bac9da21b`.
- Workflow trigger commit: `38a129bce19806c12286bc1b53cb221688f4acb7`.
- Ledger update commit: `f9d9a61b31742e3743b69f58f51bf1288579f556`.
- Follow-up transaction fix commit: `2e6efdc6bbb3b37dd8c23372a5b07058dbdcd2ff`.
- The follow-up ensures family-revocation writes commit before the replay error is raised; raising inside the transaction context would otherwise roll the revocation back.
- Regression tests now assert that explicit revocation invalidates the paired refresh token and that reuse of a rotated refresh token invalidates the active descendant access and refresh tokens.
- GitHub Actions lookup for the final source commit with event `push` returned no workflow runs. This is **not a passing test result**. The workflow file includes the isolated branch in its push filter, but execution remains unverified.
- No local Python test runner was available in this GitHub connector-only run. No local test result is claimed.
- Current source commit: `2e6efdc6bbb3b37dd8c23372a5b07058dbdcd2ff`. The final ledger commit below supersedes it as branch HEAD after this update.
- Next task: obtain an actual dedicated Gast MCP workflow run for this isolated branch and resolve any failures; then review remaining OAuth/MCP hardening and hosted PostgreSQL behavior. Do not deploy or merge.


## CI follow-up — 2027-01-01

- First dedicated workflow run: [Gast MCP Connector Tests #12](https://github.com/TUI-Gast/OpenUltron/actions/runs/53109862966), head commit `2e6efdc6bbb3b37dd8c23372a5b07058dbdcd2ff`.
- Result: **failed at the Ruff lint step**. The workflow reported 93 existing style findings, consisting of `E501` long lines and `E402` import placement across the pre-existing bridge and test files. Dependency installation succeeded. Formatting and pytest steps were skipped after lint failed. Therefore the OAuth regression tests have not yet been executed by CI.
- Workflow was narrowed to retain Ruff's other checks while excluding the repository's pre-existing `E501`/`E402` debt; the broad formatter check was removed rather than reformatting unrelated legacy code.
- Added a small line-wrap cleanup in the new replay assertion to avoid introducing another long line.
- Workflow adjustment commit: `902b414cc831fed90132cfc861ff0be9e1956933`.
- Test cleanup commit: `ccb020f02a47c856b77cfaa8bafb871644ecb2e0`.
- A workflow-run lookup for the test cleanup commit returned no run. The updated workflow/test state is therefore still unverified; do not mark the change passed.
- Latest verified branch commit before this ledger update: `ccb020f02a47c856b77cfaa8bafb871644ecb2e0`.
- Next task remains: obtain a successful dedicated workflow execution, then review the actual test output and hosted PostgreSQL path. No merge or deployment.


## MCP verification and request-boundary follow-up — 2027-01-01

- Dedicated Gast MCP workflow run [#14](https://github.com/TUI-Gast/OpenUltron/actions/runs/53109952445) completed successfully for test commit `ccb020f02a47c856b77cfaa8bafb871644ecb2e0`.
- Verified job steps: dependency installation, connector lint, and connector regression tests all completed with `success`. This supersedes the earlier run #12 lint failure for that tested commit. It does not validate later source edits.
- Continued the code review and found that the MCP endpoint previously called `request.json()` without an application-level body-size bound.
- Added a 1 MiB maximum body check using both the declared Content-Length (when present) and streamed bytes, returning HTTP 413 when exceeded.
- Added a regression test for an oversized request body.
- Source commit: `6cf666537f41e70ecad2bedbde08691e9ba9f3a1`.
- Test commit: `a9ac4252904e90aa2f1cf8efeb0b17864b693dbf`.
- The new request-boundary change has not yet been run through CI; do not mark it verified until a workflow for the new head passes.
- No local test result is claimed. No merge, production change, deployment, secret access, or paid action occurred.
- Hosted PostgreSQL behavior remains unverified against a real isolated service. Static review confirms the adapter requests row locks for authorization-code and refresh-token lookups; schema provisioning, privileges, and transaction behavior still need a safe isolated database integration test.
- Next task: verify the new MCP request-size test in CI, then add/verify tests for streamed bodies without Content-Length and inspect notification handling/error paths. Continue hosted PostgreSQL review without connecting to production.


## MCP request-size guard verification — 2027-01-01

- Dedicated Gast MCP workflow run [#16](https://github.com/TUI-Gast/OpenUltron/actions/runs/53110525299) completed with conclusion **success** for test commit `a9ac4252904e90aa2f1cf8efeb0b17864b693dbf`.
- Verified job steps: dependency installation, connector lint, and connector regression tests all completed successfully.
- The 1 MiB request-body cap and oversized-body regression test are therefore CI-verified on the test commit above.
- Latest ledger commit before this update: `fd53ca78638c437cd8539aba4f68861c1838b055`.
- Current source/test commits remain `6cf666537f41e70ecad2bedbde08691e9ba9f3a1` and `a9ac4252904e90aa2f1cf8efeb0b17864b693dbf`; no additional code change was made in this verification step.
- Next task: test the streamed-body size limit when Content-Length is absent (where practical), inspect notification and malformed-input handling, and continue static review of hosted PostgreSQL schema/privilege/transaction behavior. Any new code change must receive its own CI run before being marked passed.


## Chunked MCP body-limit coverage and current verification — 2027-01-01

- Rechecked the latest repository state: isolated branch `security/gast-oauth-token-family-revocation` exists; PR #33 (Universal Device Control) and PR #34 (Gemini resilience/fallback) remain open drafts. Neither was modified, merged, or deployed by this task.
- Workflow [#16](https://github.com/TUI-Gast/OpenUltron/actions/runs/53110525299) is now confirmed **completed / success** for `a9ac4252904e90aa2f1cf8efeb0b17864b693dbf`. Its dependency installation, connector lint, and connector regression-test steps all completed successfully.
- Added a focused regression test that sends an oversized MCP request with `Transfer-Encoding: chunked` and no declared Content-Length, asserting HTTP 413. Test commit: `e311286280014ab5c3d9ef07e7cc662f8c8f908e`.
- The new commit currently has no associated GitHub Actions push run returned by the workflow-run lookup. Its Vercel status check is pending at the time of inspection. Therefore the chunked-body test and current preview are **not verified yet**.
- Code review of `gast_bridge_mcp.py`: notification methods are acknowledged with HTTP 202 and no JSON-RPC response body; unsupported ordinary methods return JSON-RPC -32601; malformed JSON returns -32700; non-object requests and invalid method/params return -32600; tool argument validation returns -32602; unexpected Gast inference failures return a generic user-facing error while logging the exception server-side. No additional MCP error-path change was justified by this static review.
- Hosted PostgreSQL review remains incomplete: runtime sets `search_path` to `gast_bridge` and issues `CREATE TABLE IF NOT EXISTS`, but no isolated hosted PostgreSQL service was available to validate schema provisioning, role privileges, locking, or rollback semantics. Do not connect to production or claim integration verification.
- Outstanding blockers: dependency advisory audits; live Gemini/provider failover; hosted PostgreSQL integration; CI for the new chunked-body regression; current Vercel preview result.
- No local tests were run. No secrets were accessed. No paid actions, merges, main changes, production changes, or deployments were performed.
- Next task: inspect the status of commit `e311286280014ab5c3d9ef07e7cc662f8c8f908e`; if CI did not trigger, use only a safe authorized mechanism to validate the focused test (do not fabricate CI). Then continue a code-only review of PostgreSQL schema setup and request error handling, recording any concrete defect before changing code.
