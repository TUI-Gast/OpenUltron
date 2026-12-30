# Gast ↔ ChatGPT app integration

Status: architecture baseline. The existing PR is documentation-only; no live remote MCP endpoint, ChatGPT authorization flow, or cloud deployment is implemented yet.

## Goal

Let users chat with Gast from ChatGPT on the web, from any computer, without keeping their personal PC running. Later, expose a controlled OpenUltron control panel through the same app.

## Authentication decision

**Users sign in with their Gast account. A user-supplied Gast API key is not required.**

The connection flow is:
1. User selects **Connect Gast** in ChatGPT.
2. ChatGPT starts the remote app's OAuth 2.1 Authorization Code + PKCE flow.
3. The user is redirected to Gast's official sign-in/consent page.
4. The user signs in with their existing Gast account and explicitly authorizes ChatGPT.
5. Gast (or a trusted Gast authorization service) returns an authorization code to the MCP app's registered callback.
6. The MCP service exchanges the code securely and receives a scoped, revocable access token.
7. ChatGPT calls the remote MCP gateway; the gateway identifies the linked Gast user and calls Gast's internal API on that user's behalf.

Do not collect Gast passwords in the MCP gateway or ChatGPT. Do not ask users to paste API keys. Do not place access tokens in URLs, tool arguments, browser localStorage, or logs.

### Identity-provider prerequisite

Before implementing OAuth, inspect the current Gast frontend and backend to determine whether a real Gast account system and OAuth/OIDC authorization server already exist. The repository's currently documented Supabase config module is only for the optional public savings leaderboard and must not be assumed to provide user authentication.

If Gast already has an account system but no OAuth authorization server, implement a dedicated authorization/consent service integrated with that identity system. Do not build a parallel password database or invent a login endpoint. If there is no supported account system yet, that is a prerequisite to this integration and must be designed and reviewed before MCP work proceeds.

The authorization server must verify the Gast user's identity, require explicit consent, issue short-lived audience-bound tokens with minimal scopes, support refresh-token rotation where applicable, and allow users to disconnect/revoke the integration. Link each grant to one Gast user ID and enforce that identity on every upstream request.

## Verified repository constraints

- The hosted OpenUltron API is OpenAI-compatible and exposes `POST /v1/chat/completions`.
- The current API middleware supports bearer-key authentication on `/v1/*` routes when API-key authentication is enabled.
- The deployment blueprint configures `OPENJARVIS_API_KEY` as a server-side secret.
- The current API middleware compares a presented bearer key against one deployment-level key; it does not establish a Gast user identity or per-user authorization context.
- The current Supabase config module is only for the optional public savings leaderboard; it is not a general user-authentication service.
- Existing browser conversations are stored in browser `localStorage`, so they do not automatically follow a user to another computer.
- A public MCP endpoint and a reachable hosted Gast API are required. The MCP gateway must not depend on the user's personal PC.

Recheck these constraints against the implementation branch before connecting services.

## Target architecture

```text
ChatGPT on the web
  │  OAuth 2.1 + PKCE
  ▼
Gast sign-in + consent (existing Gast identity)
  │  authorization code
  ▼
OpenUltron remote MCP gateway (public HTTPS, /mcp)
  │  validates scoped, short-lived grant
  │  resolves Gast user identity
  │  applies tool allow-list, limits, and timeouts
  ▼
Gast cloud API / user-scoped service layer
  │  authorizes actions for the linked Gast user
  ▼
Configured cloud model provider
```

The gateway runs on cloud infrastructure. A user's computer may be offline while hosted Gast remains available.

## Phase 1 — chat only

Expose one narrow tool:

### `ask_gast`

Input:
- `message`: required non-empty user message, with a strict size limit.
- `conversation_id`: optional opaque ID only if the hosted API's conversation behavior and ownership checks are verified.

Behavior:
1. Require a valid MCP authorization grant created by Gast account sign-in and explicit consent.
2. Resolve the linked Gast user identity from the validated grant; never accept a user ID or credential as an untrusted tool argument.
3. Forward the message to the Gast service layer with the verified user context.
4. Ensure the Gast service layer checks that the linked user is authorized to use the selected model and conversation.
5. Return only Gast's assistant response and a safe conversation reference if one is actually supported.
6. Apply per-user request limits, timeouts, and response-size limits.
7. Never expose passwords, session cookies, access/refresh tokens, provider keys, internal prompts, server environment variables, or another user's data.

Phase 1 must not include desktop control, arbitrary shell commands, filesystem access, or other high-impact actions.

## Authentication and privacy requirements

- Use OAuth 2.1 Authorization Code + PKCE for ChatGPT app linking, backed by Gast's account identity and explicit user consent.
- Use registered redirect URIs, state, PKCE verifier/challenge, strict issuer/audience checks, and short-lived authorization codes.
- Never collect Gast passwords in the MCP service or ask users to paste API keys.
- Issue short-lived, scoped, revocable access tokens. Store signing keys and any refresh-token material securely server-side.
- Link every grant to one Gast user ID and enforce ownership at every API boundary.
- Support disconnect, token revocation, session expiry, and account deletion handling.
- Do not persist ChatGPT prompts or replies by default. If cross-device history is later added, make it an explicit feature with clear controls.
- Add request-size limits, per-user rate limits, timeouts, safe error messages, and audit metadata without logging message contents or credentials.
- Do not claim encryption-at-rest or end-to-end encryption until the selected storage and key-management implementation is verified.

## Phase 2 — read-only control panel

After chat is verified, consider read-only tools:
- `get_gast_status`
- `get_gast_models`

Return only non-secret information the linked Gast account is authorized to access. Never expose API keys, raw environment variables, or another user's data.

## Phase 3 — carefully scoped management

Only after a security review, consider user-approved actions such as changing the selected model or managing that user's own conversations. Destructive or externally visible actions require explicit confirmation and server-side authorization.

## ChatGPT distribution strategy

Do not make the product depend on a private custom MCP connection being available to a personal account.

### Primary distribution path: public app directory submission

Prepare a complete remote-MCP app package for public directory submission after the gateway is stable. Submission requirements, publisher eligibility, domain verification, website/support/privacy/terms pages, reviewer test cases, and OpenAI approval must be checked against current official requirements at submission time. Publication is not automatic and must not be claimed before approval.

A public listing does not guarantee every ChatGPT plan can install or invoke every app capability. Test the actual target account and plan before promising availability.

### Development/testing path

Use a personal custom-MCP connection only if the target account's current UI permits it. Treat this as an optional test, not the only distribution route.

### Publisher eligibility

Do not bypass identity, age, or organization requirements. If the account holder is not eligible to complete publisher verification, pause public submission until an eligible parent/guardian or authorized organization can legitimately own and supervise the publisher account and responsibilities. The server can be developed and protocol-tested independently.

## Implementation sequence

1. Audit Gast's existing account system, session model, user identity, and API authorization boundaries. Confirm whether OAuth/OIDC already exists.
2. If needed, implement a dedicated OAuth 2.1 + PKCE authorization/consent service integrated with Gast's existing identity system; do not create a duplicate password store.
3. Implement a user-scoped Gast service API so the MCP gateway can call Gast on behalf of the authenticated user without exposing a shared deployment credential.
4. Implement a minimal remote MCP `/mcp` endpoint exposing only `ask_gast`.
5. Deploy the MCP gateway and authorization service to stable HTTPS cloud hosting; keep signing keys and internal service credentials server-side.
6. Test sign-in, consent, redirect validation, PKCE, token audience/scope/expiry, logout, revocation, account isolation, rate limits, timeouts, and upstream errors.
7. Package and submit through the public app directory only after publisher eligibility and review requirements are met.
8. Verify installation and invocation from the target ChatGPT web account and plan.
9. Add read-only control-panel tools only after Phase 1 passes.

## Acceptance checks for Phase 1

- A user can connect by signing into an existing Gast account; no Gast API key entry is required.
- The MCP service never receives or stores the user's Gast password.
- ChatGPT can discover and call `ask_gast` through the public HTTPS MCP endpoint after consent.
- Each request is authorized as the correct Gast user and cannot access another user's data.
- Gast replies when the user's personal PC is fully shut down.
- The same authorized integration works from another computer after the user signs into ChatGPT.
- Missing, invalid, expired, or revoked tokens cannot access Gast.
- Tokens and session credentials never appear in tool results, URLs, frontend bundles, or logs.
- No production branch, existing desktop runtime, or current Vercel deployment is changed by this integration branch.
- Tests and deployment evidence are recorded before calling the integration working.
