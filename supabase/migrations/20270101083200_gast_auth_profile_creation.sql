create or replace function public.handle_new_gast_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id)
  values (new.id)
  on conflict (id) do nothing;
  return new;
end;
$$;

revoke all on function public.handle_new_gast_user() from public, anon, authenticated;
revoke insert on table public.profiles from authenticated;
drop policy if exists "Users create their own profile" on public.profiles;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_gast_user();
