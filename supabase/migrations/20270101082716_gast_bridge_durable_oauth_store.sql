create schema if not exists gast_bridge;
revoke all on schema gast_bridge from public, anon, authenticated;
grant usage, create on schema gast_bridge to postgres;

create table if not exists gast_bridge.oauth_clients (
  client_id text primary key,
  client_name text not null,
  redirect_uris text not null,
  created_at bigint not null
);

create table if not exists gast_bridge.oauth_requests (
  transaction_id text primary key,
  client_id text not null references gast_bridge.oauth_clients(client_id) on delete cascade,
  redirect_uri text not null,
  scope text not null,
  state text not null,
  code_challenge text not null,
  created_at bigint not null
);

create table if not exists gast_bridge.oauth_codes (
  code_hash text primary key,
  client_id text not null references gast_bridge.oauth_clients(client_id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  redirect_uri text not null,
  scope text not null,
  code_challenge text not null,
  expires_at bigint not null,
  consumed integer not null default 0 check (consumed in (0, 1))
);

create table if not exists gast_bridge.oauth_tokens (
  token_hash text primary key,
  token_type text not null check (token_type in ('access', 'refresh')),
  client_id text not null references gast_bridge.oauth_clients(client_id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  scope text not null,
  expires_at bigint not null,
  revoked integer not null default 0 check (revoked in (0, 1)),
  parent_hash text
);

create index if not exists oauth_requests_created_at_idx
  on gast_bridge.oauth_requests (created_at);
create index if not exists oauth_codes_expires_at_idx
  on gast_bridge.oauth_codes (expires_at);
create index if not exists oauth_tokens_user_type_idx
  on gast_bridge.oauth_tokens (user_id, token_type);
create index if not exists oauth_tokens_expires_at_idx
  on gast_bridge.oauth_tokens (expires_at);

comment on schema gast_bridge is
  'Private durable storage for Gast OAuth bridge; intentionally not exposed through the Supabase Data API.';
comment on table gast_bridge.oauth_tokens is
  'Stores only SHA-256 token hashes. Raw access and refresh tokens are never persisted.';
