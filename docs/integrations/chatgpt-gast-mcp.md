# Gast ↔ ChatGPT app integration

Status: architecture baseline only. No live MCP endpoint, OAuth flow, or deployment is implemented by this document.

## Goal

Let a user chat with Gast from ChatGPT on the web, from any computer, without keeping their personal PC running. Later, expose a controlled OpenUltron control panel through the same app.

## Verified repository constraints

- The browser frontend currently resolves its hosted API fallback to a Cloudflare Worker URL in `frontend/src/lib/api.ts`.
- The current Supabase config module is only for the optional public savings leaderboard; it is not a general user-authentication client.
- Existing browser conversations are stored in browser `localStorage`, so they do not automatically follow a user to another computer.
- The existing optional Supabase account work described in PR #9 is a desktop key-backup flow, not proof of a complete hosted account service or a ChatGPT OAuth integration.
- The Vercel frontend is not itself a persistent AI backend. A public MCP endpoint and a reachable Gast inference API are both required.

These boundaries must be rechecked against the branch being implemented before connecting services.

## Target architecture

```text
ChatGPT on the web
  │  OAuth 2.1 account linking
  ▼
OpenUltron MCP service (public HTTPS, /mcp)
  │  validates ChatGPT-linked user token on every call
  │  enforces per-user limits and ownership
  ▼
Gast cloud API / inference gateway
  │
  ▼
Configured cloud model provider

OpenUltron account service ── issues/validates user identity
Supabase (or another approved data store) ── per-user account data
```

The MCP service must run in cloud infrastructure, not on the user's PC. A user's computer may be offline while cloud-hosted Gast remains available.

## Phase 1 — chat only

Expose one narrow tool first:

### `ask_gast`

Input:
- `message`: required non-empty user message.
- `conversation_id`: optional opaque ID, only if the hosted Gast API supports server-side conversations.

Behavior:
1. Require a valid linked OpenUltron account.
2. Resolve the user from the verified token; never trust a user ID supplied in tool arguments.
3. Enforce per-user authorization and request limits.
4. Forward the message to the configured Gast cloud API.
5. Return Gast's response and a safe conversation reference, if available.
6. Do not expose provider keys, internal prompts, secrets, or another user's data.

Phase 1 must not include desktop control, arbitrary shell commands, filesystem access, or other high-impact actions.

## Authentication and privacy requirements

- Use OAuth 2.1 Authorization Code with PKCE for ChatGPT account linking, following the current MCP authorization contract.
- Verify access tokens on every MCP request, including issuer, audience, expiry, and scopes.
- Use refresh-token rotation or a supported refresh mechanism; do not silently depend on a short-lived token.
- Never put a Supabase service-role key, provider API key, or signing secret in frontend code or MCP tool results.
- Store only the minimum account data needed. Scope every database query by the authenticated user.
- Do not persist ChatGPT prompts or replies by default. If cross-device history is later added, make it an explicit account feature with clear controls.
- Add request size limits, rate limits, timeouts, safe error messages, and audit metadata without logging message contents or credentials.
- Do not claim encryption-at-rest or end-to-end encryption until the selected storage and key-management implementation is verified.

## Phase 2 — read-only control panel

After chat is verified, add read-only tools:
- `get_gast_status`
- `get_gast_models`
- `get_gast_profile`

Return only account-authorized, non-secret information. Do not expose API keys or raw environment variables.

## Phase 3 — carefully scoped management

Only after a security review, consider user-approved actions such as changing the selected model or managing that user's own conversations. Destructive or externally visible actions require explicit confirmation and server-side authorization.

## ChatGPT distribution strategy — blocker solution

Do not make the product depend on a private custom MCP connection being available to the developer's personal account.

### Primary distribution path: public Plugins Directory submission

OpenAI's current developer documentation supports submitting a complete plugin package containing a remote MCP server to the universal Plugins Directory shared by ChatGPT and Codex. Once approved and published, users can discover the listing and connect their account through the directory. This is the best-supported distribution route for reaching users who cannot create private custom MCP connections themselves.

Requirements before submission include:
- A stable, publicly reachable production HTTPS MCP endpoint.
- A plugin ZIP with the remote MCP URL and authentication configuration.
- Verified developer or business identity and the required Apps Management permissions.
- Website, support, privacy policy, and terms URLs.
- A domain-verification challenge served at the required well-known path.
- OAuth setup and a reviewer-ready demo account if authentication is required.
- Exactly five positive and three negative review test cases, release notes, and a demo recording.
- Successful automated checks and OpenAI review approval; publication is a separate explicit step.

A public listing does not guarantee that every ChatGPT plan can use every app capability. OpenAI says the Plugins Directory is visible across plans, while installation and invocation depend on plan, workspace, role, region, surface, and app capabilities. Therefore, test the published listing on the target Free account before promising Free-plan support.

### Development/testing path: personal plugin where account UI permits

OpenAI's developer quickstart also documents creating a personal plugin by connecting a custom MCP server and invoking it on ChatGPT web. However, the current Help Center availability page says private custom MCP server connections are available to Business and Enterprise/Edu customers. These official pages are not fully aligned. Treat personal custom-MCP creation as an optional account-level test, not as the product's only distribution route. Do not claim it works on a personal Free account until verified in that exact account.

### User age and publisher verification

Public submission requires identity verification and acceptance of developer terms. Do not bypass identity, age, or organization requirements. If the account holder is not eligible to complete publisher verification, pause public submission until an eligible parent/guardian or authorized organization can legitimately own and supervise the publisher account and responsibilities.

The server can be developed and protocol-tested independently while the account's distribution eligibility is checked.

## Implementation sequence

1. Confirm the exact hosted Gast API contract and authentication model.
2. Implement and test a minimal MCP `/mcp` endpoint with only `ask_gast`.
3. Implement OAuth 2.1 account linking and per-user token validation.
4. Deploy the MCP service to stable HTTPS cloud hosting and configure secrets server-side.
5. Test protocol initialization, tool discovery, valid auth, missing/expired auth, cross-user isolation, timeouts, provider errors, and rate limits.
6. Build a complete plugin package and submit it through the public Plugins Directory route once publisher eligibility and review requirements are met.
7. Verify installation and invocation from the target ChatGPT web account and plan; keep private custom-MCP setup as an optional development test only.
8. Add read-only control-panel tools only after Phase 1 passes.

## Acceptance checks for Phase 1

- A user can connect an OpenUltron account without sharing their provider key with ChatGPT.
- ChatGPT can discover and call `ask_gast` through the public HTTPS MCP endpoint.
- Gast replies when the user's personal PC is fully shut down.
- The same account can use Gast from another computer.
- Missing, invalid, expired, or wrong-user tokens cannot access Gast.
- One user cannot retrieve another user's conversations or settings.
- No production branch, existing desktop runtime, or current Vercel deployment is changed by this integration branch.
- Tests and deployment evidence are recorded before calling the integration working.
