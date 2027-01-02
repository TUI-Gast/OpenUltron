# Gast ↔ ChatGPT Connector

Gast exposes a narrow Model Context Protocol (MCP) endpoint for ChatGPT. The
connector lets ChatGPT discover Gast's tools and call Gast on behalf of the
Gast account holder. It does not expose the legacy server API key or grant
access to unrelated Gast endpoints.

## MCP connection

- Public Streamable HTTP endpoint: `POST /mcp`.
- Stateless JSON-RPC responses over the Streamable HTTP transport.
- Public discovery methods: `initialize`, `ping`, and `tools/list`.
- Protected tool: `ask_gast`, which sends a message to the signed-in user's
  Gast inference runtime and returns Gast's answer.
- Tool execution requires the OAuth `gast:chat` scope. Missing or invalid
  credentials return HTTP 401 with a `WWW-Authenticate` resource-metadata
  challenge so ChatGPT can discover the OAuth server.
- The initial tool surface is deliberately narrow: no arbitrary Gast tool
  execution, browser control, device control, account mutation, or file access.

The endpoint supports MCP protocol versions `2025-03-26`, `2025-06-18`, and
`2025-11-25`. It returns JSON responses; GET/SSE streaming is not currently
implemented and GET requests return HTTP 405.

## Authentication design

- OAuth 2.1 Authorization Code flow with mandatory PKCE S256.
- ChatGPT is a public OAuth client; no client secret is issued or expected.
- Dynamic Client Registration is available at `POST /oauth/register`.
- Gast account sign-in and consent use the same Supabase Auth project as Gast.
  The browser sends the Supabase access token only to `/oauth/approve`; the
  server validates it with Supabase `/auth/v1/user`.
- The OAuth authorization request must include the MCP `resource` identifier.
  The token exchange and refresh requests must repeat the same resource value.
  The server rejects a resource that does not match the canonical Gast MCP
  origin and includes the resource in token responses.
- Authorization codes are one-time, short-lived, and bound to the exact
  registered redirect URI and PKCE challenge.
- Access and refresh tokens are random opaque values. Only SHA-256 hashes are
  stored. Access tokens expire after one hour; refresh tokens rotate and expire
  after 30 days.
- Revocation is available at `POST /oauth/revoke`.
- The API enforces scopes on every bridge endpoint and MCP tool call.

## Required feature-environment configuration

Set these only on the isolated `gast-feature-backend` Render service, never on
the production service:

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | URL of the exact Supabase project used by Gast account login |
| `SUPABASE_ANON_KEY` | That project's public anon/publishable key; never use a service-role key here |
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Required by the current Render start command to initialize the Gemini inference engine |
| `GAST_BRIDGE_DATABASE_URL` | PostgreSQL URL for a dedicated restricted database role and durable token storage |
| `GAST_MCP_RESOURCE_URL` | Canonical public HTTPS origin of the isolated MCP service, e.g. `https://gast-feature-backend.onrender.com` |
| `OPENJARVIS_PHONE_LINK_DISABLED` | Set to `true` for the isolated hosted service; keep the existing `OPENJARVIS_API_KEY` configured |

Do not put credentials in source code, GitHub, browser-visible frontend
configuration (except the Supabase public anon key), or chat messages.

### Durable PostgreSQL storage

SQLite is retained for local development and tests. Do not use the SQLite
fallback on Render: its filesystem can be replaced during restarts/deploys,
which would invalidate OAuth clients and sessions.

In the Gast Supabase SQL editor, create a dedicated role and schema. Replace the
password placeholder with a newly generated database password and keep it
private:

```sql
create role gast_bridge_api login password 'REPLACE_WITH_A_RANDOM_PASSWORD';
create schema gast_bridge authorization gast_bridge_api;
```

Use the Supabase connection details to form `GAST_BRIDGE_DATABASE_URL` with
that restricted role and SSL enabled (`sslmode=require`). The bridge sets its
PostgreSQL search path to the dedicated `gast_bridge` schema and creates its
own tables there. Do not use the Supabase `postgres` superuser or a
service-role key for this connection.

If the role/schema or connection string is not configured, OAuth storage will
not be ready. The service must not be considered production-ready until the
PostgreSQL connection is configured and the database health check succeeds.

## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `POST /mcp` | ChatGPT MCP Streamable HTTP endpoint |
| `POST /oauth/register` | Register a public PKCE client |
| `GET /oauth/authorize` | Start Gast sign-in and consent |
| `POST /oauth/approve` | Verify the Gast Supabase session and issue a one-time code |
| `POST /oauth/token` | Exchange a code or rotate a refresh token |
| `POST /oauth/revoke` | Revoke an access or refresh token |
| `GET /.well-known/oauth-authorization-server` | OAuth authorization-server metadata |
| `GET /.well-known/oauth-protected-resource` | MCP protected-resource metadata |
| `GET /v1/bridge/capabilities` | Discover the authorized bridge capability |
| `POST /v1/bridge/chat` | Send a message to Gast through the REST bridge |
| `GET /v1/bridge/connections/current` | Read current account and granted scopes |

Supported scopes: `gast:chat` and `gast:account:read`. Tool scopes are
deliberately not issued until a separately reviewed tool-execution surface is
implemented.

## ChatGPT setup

There are two different ways to connect an MCP server:

1. **Direct custom MCP connection:** Add the Render endpoint
   `https://gast-feature-backend.onrender.com/mcp` from ChatGPT Plugins →
   Add custom MCP server, choose OAuth, and complete Gast sign-in. OpenAI
   documents this direct connection path for Business and Enterprise/Edu
   workspaces; it is not available on the Free plan.
2. **Sites-hosted plugin:** OpenAI documents that a plugin with an MCP app
   hosted on ChatGPT Sites can be created on any ChatGPT plan. This is the
   recommended route for a Free-plan account. Sites publishing provisions the
   canonical private plugin; do not create a duplicate plugin archive around
   the same Site.

The current Render endpoint is the remote Gast backend, not a ChatGPT Sites
deployment. A Sites-hosted MCP app still needs to connect securely to the Gast
API using per-user Gast authorization. Its Site-side implementation and
publishing must be completed through the Sites MCP workflow before claiming
that Gast is installable on a Free account.

## Verification status

Automated tests cover client registration, exact redirect matching, mandatory
PKCE, resource matching, one-time code redemption, token expiry/revocation
paths, refresh-token rotation, scope enforcement, Gast account verification,
MCP initialization, tool discovery, authentication challenges, and the
authenticated `ask_gast` call adapter.

Live Gast login and a live model response require the isolated Render service
to be configured with the matching Supabase project, durable PostgreSQL
storage, the canonical MCP resource URL, and a working inference provider.
The current Render start command uses Gemini, so it needs
`GEMINI_API_KEY` or `GOOGLE_API_KEY`; configure a separate provider key as
well only if live fallback testing is required.
