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
