\set ON_ERROR_STOP on
begin;
insert into auth.users (id) values
 ('24198aca-499d-4ffe-bf9a-b2ec96054a4d'), ('9ec72ee4-7696-42d3-aebb-abc4c6c477eb');
insert into auth.sessions (id, user_id) values
 ('728723ef-6745-4f4b-9db3-3cd23a74ff76', '24198aca-499d-4ffe-bf9a-b2ec96054a4d');
set local role authenticated;
select set_config('request.jwt.claim.sub', '24198aca-499d-4ffe-bf9a-b2ec96054a4d', true);
select set_config('request.jwt.claims', '{"session_id":"728723ef-6745-4f4b-9db3-3cd23a74ff76"}', true);
do $$
begin
    if not public.rpn_current_workspace_session_active() then raise exception 'Active session denied'; end if;
    if has_function_privilege('anon', 'public.rpn_current_workspace_session_active()', 'execute') then
        raise exception 'Anonymous role can check sessions';
    end if;
    perform set_config('request.jwt.claim.sub', '9ec72ee4-7696-42d3-aebb-abc4c6c477eb', true);
    if public.rpn_current_workspace_session_active() then raise exception 'Cross-account session accepted'; end if;
    perform set_config('request.jwt.claim.sub', '24198aca-499d-4ffe-bf9a-b2ec96054a4d', true);
    perform set_config('request.jwt.claims', '{"session_id":"malformed"}', true);
    if public.rpn_current_workspace_session_active() then raise exception 'Malformed session accepted'; end if;
    perform set_config('request.jwt.claims', '{"session_id":"728723ef-6745-4f4b-9db3-3cd23a74ff76","is_anonymous":true}', true);
    if public.rpn_current_workspace_session_active() then raise exception 'Anonymous identity accepted'; end if;
end $$;
reset role;
delete from auth.sessions where id = '728723ef-6745-4f4b-9db3-3cd23a74ff76';
set local role authenticated;
select set_config('request.jwt.claims', '{"session_id":"728723ef-6745-4f4b-9db3-3cd23a74ff76"}', true);
do $$
begin
    if public.rpn_current_workspace_session_active() then raise exception 'Revoked session accepted'; end if;
end $$;
rollback;
