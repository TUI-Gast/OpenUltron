create index if not exists oauth_requests_client_id_idx
  on gast_bridge.oauth_requests (client_id);
create index if not exists oauth_codes_client_id_idx
  on gast_bridge.oauth_codes (client_id);
create index if not exists oauth_codes_user_id_idx
  on gast_bridge.oauth_codes (user_id);
create index if not exists oauth_tokens_client_id_idx
  on gast_bridge.oauth_tokens (client_id);
