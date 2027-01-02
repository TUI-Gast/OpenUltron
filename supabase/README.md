# OpenUltron / Gast Supabase setup

Project: `openultron` (`loskamhgxjmtxsblreqd`), EU Central.

Supabase Auth provides email/password accounts. The desktop account panel and Gast OAuth consent flow verify accounts against this project. The frontend uses only the project's **publishable** API key; no service-role key is embedded in a client.

## Authentication

- Email/password sign-up and sign-in use Supabase Auth REST endpoints.
- The OAuth bridge validates the signed-in Gast user with `/auth/v1/user`.
- Supabase access and refresh tokens in the desktop app are kept in the OS credential store, not browser `localStorage`.
- Email confirmation behavior is controlled by the Supabase Auth project settings.
- A database trigger creates a minimal `public.profiles` row for each new Auth user.
- The profile trigger is a tightly scoped `SECURITY DEFINER` function with an empty search path and no execute grants for client roles.
- A live sign-up/sign-in test is still required before release.

## Durable Gast database

The project uses Supabase PostgreSQL 17 in EU Central.

### User-owned application data

- `public.profiles`: one profile per Auth user.
- `public.conversations`: durable conversation metadata owned by one Auth user.
- `public.messages`: durable messages linked to both the conversation and its owner.
- `public.user_provider_credentials`: client-encrypted Gemini provider backup.

RLS is enabled on all four public tables. Profile and conversation policies compare the row owner to `auth.uid()`; updates check both the old and new owner. Users can read and update only their own profile; they cannot insert profile rows directly because the Auth trigger creates those. Messages can be read only by their owner, and authenticated clients can insert only their own `user` messages. Assistant/system messages are reserved for trusted server-side code. A composite foreign key prevents a message from being attached to another user's conversation.

Anonymous access is revoked. Authenticated roles receive only the table operations needed by these policies. The app still needs to connect its conversation UI to these tables; schema creation alone does not mean chat history is already syncing.

### Private OAuth storage

The `gast_bridge` schema stores OAuth clients, pending authorization requests, hashed authorization codes, and hashed access/refresh tokens. It is intentionally not exposed through the Supabase Data API; `anon` and `authenticated` have no schema usage. The bridge stores token hashes rather than raw bearer tokens.

Hosted Gast backend deployments must set `GAST_BRIDGE_DATABASE_URL` to a PostgreSQL connection string for this project. Use a Supabase direct connection or session-mode pooler connection, with SSL enabled. Keep the password in the backend's secret environment configuration; never put the connection string in source code or frontend variables. The bridge intentionally refuses SQLite fallback on hosted Render deployments.

The bridge also requires:
- `SUPABASE_URL=https://loskamhgxjmtxsblreqd.supabase.co`
- `SUPABASE_ANON_KEY` set to this project's publishable key (the variable name is retained for compatibility; the value is not a service-role key).

Do not put the database connection string or a Supabase secret/service-role key in any `VITE_` or `NEXT_PUBLIC_` variable.

## Encrypted provider backup

The `user_provider_credentials` table stores only client-encrypted Gemini credentials. Encryption happens on the device with AES-256-GCM; the encryption key is derived from a user-held vault passphrase using PBKDF2-SHA-256 (310,000 iterations). The passphrase and plaintext Gemini key are never sent to Supabase. Users must retain the vault passphrase to restore a backup.

The local Gemini key is also stored in the desktop app's OS secure-storage path. Custom OpenAI-compatible inference source settings are not synchronized or modified.

## Applied migrations

- `20261229130520_user_encrypted_provider_credentials.sql`
- `20270101082716_gast_bridge_durable_oauth_store.sql`
- `20270101082740_gast_bridge_foreign_key_indexes.sql`
- `20270101082838_gast_user_data_and_rls.sql`
- `20270101083200_gast_auth_profile_creation.sql`

## Security notes

- Never add a Supabase secret/service-role key to frontend code.
- Do not store plaintext Gemini keys or raw OAuth bearer tokens in Postgres.
- The encrypted provider backup cannot be recovered if its vault passphrase is lost.
- The local OS secure store remains the source used by the local inference engine.
- Custom inference URL/model/engine/API-key settings remain local and separate.
- User-data isolation must be re-tested with two real Auth accounts before public release.
