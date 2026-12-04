\set ON_ERROR_STOP on
begin;
insert into auth.users (id) values ('cd325a24-8966-49fc-985e-1a3a5737d693');
set local role authenticated;
select set_config('request.jwt.claim.sub','cd325a24-8966-49fc-985e-1a3a5737d693',true);
select set_config('request.jwt.claims','{"is_anonymous":true}',true);
do $$
begin
    if public.rpn_ensure_personal_workspace() then raise exception 'Anonymous workspace provisioning'; end if;
end $$;
select set_config('request.jwt.claims','{}',true);
do $$
begin
    if not public.rpn_ensure_personal_workspace() or not public.rpn_ensure_personal_workspace() then
        raise exception 'Could not provision a personal workspace';
    end if;
    if (select count(*) from public.rpn_list_workspaces()) <> 1 then raise exception 'Duplicate workspace'; end if;
    if not exists (select 1 from public.rpn_list_workspaces() where title = 'Personal research') then
        raise exception 'Default title missing';
    end if;
end $$;
select set_config('request.jwt.claim.sub','66666666-6666-4666-8666-666666666666',true);
do $$
begin
    if not public.rpn_ensure_personal_workspace() then raise exception 'Existing owner rejected'; end if;
    if exists (select 1 from public.rpn_list_workspaces() where title = 'Personal research') then
        raise exception 'Provisioning changed an existing owner''s workspaces';
    end if;
    if has_function_privilege('anon','public.rpn_ensure_personal_workspace()','EXECUTE') then
        raise exception 'Anonymous role can invoke workspace provisioning';
    end if;
end $$;
rollback;
