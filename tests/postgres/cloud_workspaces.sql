\set ON_ERROR_STOP on

insert into auth.users values ('11111111-1111-4111-8111-111111111111'), ('22222222-2222-4222-8222-222222222222');
set role anon;
do $$
begin
    begin
        perform public.rpn_list_workspaces();
        raise exception 'anonymous access succeeded';
    exception when insufficient_privilege then null;
    end;
end
$$;
reset role;

set role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', false);
do $$
declare
    mine uuid;
begin
    select id into strict mine from public.rpn_create_workspace(' First ');
    perform set_config('rpn_test.first_workspace', mine::text, false);
    if (select title from public.rpn_list_workspaces()) <> 'First' then
        raise exception 'created workspace could not be listed';
    end if;
    perform public.rpn_create_workspace('Second');
    perform public.rpn_create_workspace('Third');
    begin
        perform public.rpn_create_workspace('Fourth');
        raise exception 'workspace cap did not apply' using errcode = 'XX000';
    exception when raise_exception then
        if sqlerrm <> 'Workspace quota reached.' then raise; end if;
    end;
    if (select theme from public.rpn_update_workspace(mine, 'Renamed', 'dark')) <> 'dark' then
        raise exception 'preferences did not persist';
    end if;
    begin
        update rpn_cloud.workspaces set owner_id = '22222222-2222-4222-8222-222222222222';
        raise exception 'owner was changed';
    exception when insufficient_privilege then null;
    end;
end
$$;

select set_config('request.jwt.claim.sub', '22222222-2222-4222-8222-222222222222', false);
do $$
declare
    other uuid := current_setting('rpn_test.first_workspace')::uuid;
begin
    if exists(select 1 from public.rpn_list_workspaces()) or exists(select 1 from rpn_cloud.workspaces) then
        raise exception 'workspace leaked to another account';
    end if;
    if exists(select 1 from public.rpn_update_workspace(other, 'Hijack', 'light')) then
        raise exception 'cross-account update succeeded';
    end if;
    if public.rpn_delete_workspace(other) then raise exception 'cross-account deletion succeeded'; end if;
    begin
        insert into rpn_cloud.workspaces(owner_id, slot, title)
            values ('11111111-1111-4111-8111-111111111111', 1, 'Hijack');
        raise exception 'owner spoofing succeeded';
    exception when insufficient_privilege then null;
    end;
    perform public.rpn_create_workspace('Independent');
end
$$;
select set_config('request.jwt.claims', '{"is_anonymous":true}', false);
do $$
begin
    if exists(select 1 from public.rpn_list_workspaces()) then
        raise exception 'anonymous Auth account read persistent rows';
    end if;
    begin
        perform public.rpn_create_workspace('Anonymous write');
        raise exception 'anonymous Auth account created a persistent workspace';
    exception when insufficient_privilege then null;
    end;
end
$$;
select set_config('request.jwt.claims', '{}', false);
reset role;

delete from auth.users where id = '22222222-2222-4222-8222-222222222222';
set role authenticated;
do $$
begin
    if exists(select 1 from public.rpn_list_workspaces()) then raise exception 'deleted account retained a workspace'; end if;
end
$$;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', false);
do $$
begin
    if (select count(*) from public.rpn_list_workspaces()) <> 3 then raise exception 'unrelated account changed'; end if;
    if not public.rpn_delete_workspace(current_setting('rpn_test.first_workspace')::uuid) then
        raise exception 'owner deletion failed';
    end if;
    perform public.rpn_create_workspace('Reused slot');
end
$$;
reset role;
