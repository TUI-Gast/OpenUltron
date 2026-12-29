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

create index if not exists user_provider_credentials_updated_at_idx
  on public.user_provider_credentials (updated_at desc);
