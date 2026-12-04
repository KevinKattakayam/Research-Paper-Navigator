-- Install before enabling public Google login. Activate via the _Before User Created_ hook.
begin;
grant usage on schema rpn_cloud to supabase_auth_admin;
create table rpn_cloud.public_signup_days (
    signup_day date primary key,
    accepted integer not null check (accepted between 1 and 24)
);
alter table rpn_cloud.public_signup_days enable row level security;
alter table rpn_cloud.public_signup_days force row level security;
revoke all on rpn_cloud.public_signup_days from public, anon, authenticated, service_role;
grant select, insert, update, delete on rpn_cloud.public_signup_days to supabase_auth_admin;
create policy auth_server_signups on rpn_cloud.public_signup_days to supabase_auth_admin
    using (true) with check (true);

create function public.rpn_gate_public_signup(event jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
    today date := (now() at time zone 'UTC')::date;
begin
    if event #>> '{user,app_metadata,provider}' is distinct from 'google'
        or event #>> '{user,is_anonymous}' = 'true' then
        return jsonb_build_object('error',jsonb_build_object(
            'http_code',403,'message','Create an account with Google.'));
    end if;
    delete from rpn_cloud.public_signup_days where signup_day < today - 7;
    insert into rpn_cloud.public_signup_days as d(signup_day,accepted) values(today,1)
    on conflict (signup_day) do update set accepted = d.accepted + 1 where d.accepted < 24;
    if not found then
        return jsonb_build_object('error',jsonb_build_object(
            'http_code',429,'message','New account capacity is full for today. Try again tomorrow.'));
    end if;
    return '{}'::jsonb;
end;
$$;
revoke all on function public.rpn_gate_public_signup(jsonb) from public, anon, authenticated, service_role;
grant execute on function public.rpn_gate_public_signup(jsonb) to supabase_auth_admin;
commit;
