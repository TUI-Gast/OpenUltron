# Gast ↔ ChatGPT Bridge

The bridge exposes a narrow OAuth-protected interface for ChatGPT to communicate
with Gast. It does not expose the legacy server API key or grant access to
unrelated Gast endpoints.

## Authentication design

- OAuth 2.1 Authorization Code flow with mandatory PKCE S256.
- ChatGPT is a public OAuth client; no client secret is issued or expected.
- Dynamic Client Registration is available at `POST /oauth/register`.
- The Gast consent page signs in against the same Supabase Auth project used by
  Gast. The browser sends the Supabase access token only to `/oauth/approve`;
  the server validates it with Supabase `/auth/v1/user`.
- OAuth authorization codes are one-time, short-lived, and bound to the exact
  registered redirect URI and PKCE challenge.
- Access and refresh tokens are random opaque values. Only SHA-256 hashes are
  stored. Access tokens expire after one hour; refresh tokens rotate and expire
  after 30 days.
- Revocation is available at `POST /oauth/revoke`.
- The API enforces scopes on every bridge endpoint.

## Required feature-environment configuration

Set these only on the isolated `gast-feature-backend` Render service, never on
the production service:

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | URL of the exact Supabase project used by Gast account login |
| `SUPABASE_ANON_KEY` | That project's public anon/publishable key; never use a service-role key here |
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Required by the current Render start command to initialize the Gemini inference engine |
| `GAST_BRIDGE_DATABASE_URL` | PostgreSQL URL for a dedicated restricted database role and durable token storage |
| `OPENJARVIS_PHONE_LINK_DISABLED` | Set to `true` for the hosted service; the existing `OPENJARVIS_API_KEY` must remain configured |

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
own tables there. Do not use the Supabase `postgres` superuser or a service-role
key for this connection.

If the role/schema or connection string is not configured, OAuth storage will
not be ready. The service must not be considered production-ready until the
PostgreSQL connection is configured and the database health check succeeds.

## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `POST /oauth/register` | Register a public PKCE client |
| `GET /oauth/authorize` | Start Gast sign-in and consent |
| `POST /oauth/approve` | Verify the Gast Supabase session and issue a one-time code |
| `POST /oauth/token` | Exchange a code or rotate a refresh token |
| `POST /oauth/revoke` | Revoke an access or refresh token |
| `GET /.well-known/oauth-authorization-server` | OAuth authorization-server metadata |
| `GET /.well-known/oauth-protected-resource` | Protected-resource metadata |
| `GET /v1/bridge/capabilities` | Discover the authorized bridge capability |
| `POST /v1/bridge/chat` | Send a message to Gast |
| `GET /v1/bridge/connections/current` | Read current account and granted scopes |

Supported scopes: `gast:chat` and `gast:account:read`. Tool scopes are deliberately
not issued until a separately reviewed tool-execution surface is implemented.

## Verification status

Automated tests cover client registration, exact redirect matching, mandatory
PKCE, one-time code redemption, token expiry/revocation paths, refresh-token
rotation, scope enforcement, Gast account verification, and the chat adapter.
Live Gast login and a live model response require the isolated Render service
to be configured with the matching Supabase project, durable PostgreSQL
storage, and a working inference provider. The current Render start command
uses Gemini, so it needs `GEMINI_API_KEY` or `GOOGLE_API_KEY`; configure a
separate provider key as well only if live fallback testing is required.
