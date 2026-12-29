# OpenUltron Supabase setup

Project: `openultron` (`loskamhgxjmtxsblreqd`), EU Central.

Email/password authentication uses Supabase Auth's built-in email provider. The app uses the Auth REST endpoints directly and only embeds the project's **publishable** API key in the desktop frontend. No service-role key is used by the client.

## Encrypted provider backup

The `user_provider_credentials` table stores only client-encrypted Gemini credentials. Encryption happens on the device with AES-256-GCM; the encryption key is derived from a user-held vault passphrase using PBKDF2-SHA-256 (310,000 iterations). The passphrase and plaintext Gemini key are never sent to Supabase. Users must retain the vault passphrase to restore a backup.

The table has RLS enabled and grants authenticated users access only to rows where `user_id = auth.uid()`. Anonymous access is revoked. The local Gemini key is also stored in the desktop app's existing OS secure-storage path. Supabase access and refresh tokens are stored separately in the OS credential store, not browser `localStorage`. The custom OpenAI-compatible inference source settings are not synchronized or modified.

## Database SQL

The applied migration is `supabase/migrations/20261229130520_user_encrypted_provider_credentials.sql`. The SQL below is the schema applied to the OpenUltron project:

```sql
create table if not exists public.user_provider_credentials (
  user_id uuid not null references auth.users(id) on delete cascade,
  provider text not null check (provider in ('google-gemini')),
  ciphertext text not null,
  iv text not null,
  salt text not null,
  crypto_version integer not null default 1 check (crypto_version = 1),
  updated_at timestamptz not null default now(),
  primary key (user_id, provider)
);

alter table public.user_provider_credentials enable row level security;

revoke all on table public.user_provider_credentials from anon;
revoke all on table public.user_provider_credentials from authenticated;
grant select, insert, update, delete on table public.user_provider_credentials to authenticated;

create policy "Users manage only their own encrypted provider credentials"
  on public.user_provider_credentials
  for all
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
```

## Authentication

The app offers optional email/password account creation and sign-in. If email confirmation is enabled in the Supabase Auth settings, new users must confirm their email before signing in. The app does not require an OpenUltron account for ordinary local inference.

## Security notes

- Never add a Supabase secret/service-role key to frontend code.
- Do not store plaintext Gemini keys in Postgres.
- The encrypted backup cannot be recovered if the vault passphrase is lost.
- The local OS secure store remains the source used by the local inference engine.
- Supabase session tokens are kept in a separate OS credential-store entry; they are not persisted in browser storage.
- Custom inference URL/model/engine/API-key settings remain local and separate.
