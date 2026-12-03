-- Provision on authorised first sign-in, independent of Auth Admin.
begin;
create function public.rpn_ensure_personal_workspace()
returns boolean language plpgsql volatile security invoker set search_path = '' as $$
declare
    actor uuid := auth.uid();
begin
    if actor is null or auth.jwt()->>'is_anonymous' = 'true' then
        return false;
    end if;
    -- The owner/slot key makes concurrent first sign-ins safe.
    insert into rpn_cloud.workspaces(owner_id,slot,title)
    select actor,1,'Personal research'
    where not exists (select 1 from rpn_cloud.workspaces w where w.owner_id = actor)
    on conflict (owner_id,slot) do nothing;
    return exists (select 1 from rpn_cloud.workspaces w where w.owner_id = actor);
end;
$$;
revoke all on function public.rpn_ensure_personal_workspace() from public, anon, authenticated, service_role;
grant execute on function public.rpn_ensure_personal_workspace() to authenticated;
commit;
