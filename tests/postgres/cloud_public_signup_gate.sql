\set ON_ERROR_STOP on
begin;
set local role supabase_auth_admin;
do $$
declare
    google_event jsonb := '{"user":{"app_metadata":{"provider":"google"}}}';
    direct_email jsonb := '{"user":{"app_metadata":{"provider":"email"},"user_metadata":{"provider":"google"}}}';
begin
    if public.rpn_gate_public_signup(direct_email)->'error'->>'http_code' is distinct from '403'
        or public.rpn_gate_public_signup('{}')->'error'->>'http_code' is distinct from '403' then
        raise exception 'Unexpected provider accepted';
    end if;
    for n in 1..24 loop
        if public.rpn_gate_public_signup(google_event) <> '{}'::jsonb then
            raise exception 'Valid signup rejected early';
        end if;
    end loop;
    if public.rpn_gate_public_signup(google_event)->'error'->>'http_code' is distinct from '429' then
        raise exception 'Signup quota was bypassed';
    end if;
    if has_function_privilege('authenticated','public.rpn_gate_public_signup(jsonb)','EXECUTE')
        or has_function_privilege('anon','public.rpn_gate_public_signup(jsonb)','EXECUTE') then
        raise exception 'Application users can call Auth hook';
    end if;
end $$;
rollback;
