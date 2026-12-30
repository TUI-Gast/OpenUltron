# Gast ↔ ChatGPT app integration

Status: architecture baseline. The existing PR is documentation-only; no live remote MCP endpoint, ChatGPT authorization flow, or cloud deployment is implemented yet.

## Goal

Let a user chat with Gast from ChatGPT on the web, from any computer, without keeping their personal PC running. Later, expose a controlled OpenUltron control panel through the same app.

## Verified repository constraints

- The hosted OpenUltron API is OpenAI-compatible and exposes `POST /v1/chat/completions`.
- The existing API server accepts `Authorization: Bearer <key>` on `/v1/*` routes when API-key authentication is enabled.
- The deployment blueprint configures `OPENJARVIS_API_KEY` as a server-side secret.
- The current server authentication implementation compares a presented bearer key against one deployment-level key. It does not currently provide per-user API-key issuance, revocation, or scoped-key management.
- The current Supabase config module is only for the optional public savings leaderboard; it is not a general user-authentication service.
- Existing browser conversations are stored in browser `localStorage`, so they do not automatically follow a user to another computer.
- The Vercel frontend is not itself a persistent AI backend. A public MCP endpoint and a reachable hosted Gast API are both required.

Recheck these constraints against the implementation branch before connecting services.

## Non-negotiable authentication decision

**A Gast API key is required. A Gast account/login is not required.**

The integration must not ask users to create or sign into a Gast/OpenUltron account. The user's Gast API key is the credential that authorizes access to Gast.

For ChatGPT app authorization, use an OAuth 2.1 Authorization Code + PKCE flow whose authorization step collects and validates the user's Gast API key. After successful validation, issue a short-lived, revocable MCP access token. The raw Gast API key must never be returned to ChatGPT as a tool result, embedded in a URL, or written to logs.

The authorization service must store the Gast key encrypted at rest (or use an approved secret store), associate it only with the opaque integration grant, and support revocation. Do not invent a key-validation endpoint: validate against the real hosted Gast API using its documented authenticated endpoint.

### Existing API-key limitation

The current hosted API implementation uses one deployment-level `OPENJARVIS_API_KEY`; it does not yet support multiple independently issued user keys. That is sufficient only for a controlled single-owner MVP. Before public multi-user release, implement a proper Gast API-key management layer with secure key issuance, hashing at rest where keys are only verified, scopes, revocation, rotation, and per-key rate limits. Do not expose the deployment's shared server key to end users.

## Target architecture

```text
ChatGPT on the web
  │  OAuth 2.1 + PKCE (Gast API key is the credential)
  ▼
OpenUltron remote MCP gateway (public HTTPS, /mcp)
  │  validates short-lived MCP grant
  │  resolves the encrypted Gast API key
  │  applies tool allow-list, limits, and timeouts
  ▼
Hosted Gast API (Authorization: Bearer <Gast API key>)
  │  POST /v1/chat/completions
  ▼
Configured cloud model provider
```

The MCP gateway must run on cloud infrastructure, not on the user's PC. A user's computer may be offline while hosted Gast remains available.

## Phase 1 — chat only

Expose one narrow tool:

### `ask_gast`

Input:
- `message`: required non-empty user message, with a strict size limit.
- `conversation_id`: optional opaque ID only if the hosted API's conversation behavior is verified.

Behavior:
1. Require a valid MCP authorization grant created using a Gast API key.
2. Resolve the encrypted key from the server-side grant; never accept a Gast API key as a tool argument.
3. Forward the message to the configured hosted Gast API using `Authorization: Bearer <key>`.
4. Return only Gast's assistant response and a safe conversation reference if one is actually supported.
5. Apply per-grant request limits, timeouts, and response-size limits.
6. Never expose provider keys, Gast API keys, internal prompts, server environment variables, or another user's data.

Phase 1 must not include desktop control, arbitrary shell commands, filesystem access, or other high-impact actions.

## Authentication and privacy requirements

- Use OAuth 2.1 Authorization Code with PKCE for ChatGPT app linking; the user proves possession of a Gast API key instead of signing into a Gast account.
- Validate the Gast API key against the real hosted API before issuing a grant.
- Verify MCP access tokens on every request, including issuer, audience, expiry, and scopes.
- Store Gast API keys only in an encrypted server-side secret store; never in frontend code, browser storage, tool arguments, or MCP results.
- Support disconnect/revocation and key rotation.
- Do not persist ChatGPT prompts or replies by default. If cross-device history is later added, make it an explicit feature with clear controls.
- Add request-size limits, rate limits, timeouts, safe error messages, and audit metadata without logging message contents or credentials.
- Do not claim encryption-at-rest or end-to-end encryption until the selected storage and key-management implementation is verified.

## Phase 2 — read-only control panel

After chat is verified, consider read-only tools:
- `get_gast_status`
- `get_gast_models`

Return only non-secret information that the authenticated Gast API key is authorized to access. Do not expose API keys or raw environment variables.

## Phase 3 — carefully scoped management

Only after a security review, consider user-approved actions such as changing the selected model or managing that user's own conversations. Destructive or externally visible actions require explicit confirmation and server-side authorization.

## ChatGPT distribution strategy

Do not make the product depend on a private custom MCP connection being available to a personal account.

### Primary distribution path: public Plugins Directory submission

Prepare a complete remote-MCP plugin package for the public Plugins Directory after the gateway is stable. Submission requires an eligible verified publisher, a stable public HTTPS endpoint, website/support/privacy/terms pages, domain verification, working authorization, reviewer test cases, release notes, a demo recording, automated checks, and OpenAI review approval. Publication is not automatic and must not be claimed before approval.

A public listing does not guarantee every ChatGPT plan can install or invoke every app capability. Test the actual target account and plan before promising availability.

### Development/testing path

Use a personal custom-MCP connection only if the target account's current UI permits it. Treat this as an optional test, not the only distribution route.

### Publisher eligibility

Do not bypass identity, age, or organization requirements. If the account holder is not eligible to complete publisher verification, pause public submission until an eligible parent/guardian or authorized organization can legitimately own and supervise the publisher account and responsibilities. The server can be developed and protocol-tested independently.

## Implementation sequence

1. Confirm the hosted Gast API URL, exact `/v1/chat/completions` request/response behavior, and API-key validation behavior.
2. Define the key-management approach. The current deployment-wide key is single-owner only; public multi-user release needs independently revocable keys or a secure grant store.
3. Implement a minimal remote MCP `/mcp` endpoint exposing only `ask_gast`.
4. Implement the OAuth 2.1 + PKCE authorization flow that accepts a Gast API key, validates it, and creates a revocable grant without a Gast account.
5. Deploy the MCP gateway to stable HTTPS cloud hosting and configure all secrets server-side.
6. Test MCP initialization, tool discovery, valid/missing/invalid/expired/revoked grants, upstream authentication failures, rate limits, timeouts, provider errors, and cross-grant isolation.
7. Package and submit through the public Plugins Directory only after publisher eligibility and review requirements are met.
8. Verify installation and invocation from the target ChatGPT web account and plan.
9. Add read-only control-panel tools only after Phase 1 passes.

## Acceptance checks for Phase 1

- A user can connect using a valid Gast API key without creating or signing into a Gast account.
- ChatGPT can discover and call `ask_gast` through the public HTTPS MCP endpoint.
- Gast replies when the user's personal PC is fully shut down.
- The same authorized integration works from another computer.
- Missing, invalid, expired, or revoked credentials cannot access Gast.
- One integration grant cannot read another grant's stored credentials or conversation data.
- Gast API keys and provider credentials never appear in tool results, URLs, frontend bundles, or logs.
- No production branch, existing desktop runtime, or current Vercel deployment is changed by this integration branch.
- Tests and deployment evidence are recorded before calling the integration working.
