-- Native persistent workspace catalogue. The rpn_cloud schema stays outside the Data API's exposed schemas.
begin;

create schema rpn_cloud;
revoke all on schema rpn_cloud from public, anon, authenticated, service_role;
grant usage on schema rpn_cloud to authenticated;

create table rpn_cloud.workspaces (
    id uuid primary key default pg_catalog.gen_random_uuid(),
    owner_id uuid not null references auth.users(id) on delete cascade,
    slot smallint not null check (slot between 1 and 3),
    title text not null check (pg_catalog.char_length(title) between 1 and 100 and title = pg_catalog.btrim(title)),
    theme text not null default 'system' check (theme in ('system', 'light', 'dark')),
    created_at timestamptz not null default pg_catalog.now(),
    unique (owner_id, slot)
);

alter table rpn_cloud.workspaces enable row level security;
alter table rpn_cloud.workspaces force row level security;
revoke all on table rpn_cloud.workspaces from public, anon, authenticated, service_role;
grant select, insert, delete on rpn_cloud.workspaces to authenticated;
grant update (title, theme) on rpn_cloud.workspaces to authenticated;

create policy owner_read on rpn_cloud.workspaces for select to authenticated
    using ((select auth.uid()) = owner_id and (select auth.jwt()->>'is_anonymous') is distinct from 'true');
create policy owner_insert on rpn_cloud.workspaces for insert to authenticated
    with check ((select auth.uid()) = owner_id and (select auth.jwt()->>'is_anonymous') is distinct from 'true');
create policy owner_update on rpn_cloud.workspaces for update to authenticated
    using ((select auth.uid()) = owner_id and (select auth.jwt()->>'is_anonymous') is distinct from 'true')
    with check ((select auth.uid()) = owner_id and (select auth.jwt()->>'is_anonymous') is distinct from 'true');
create policy owner_delete on rpn_cloud.workspaces for delete to authenticated
    using ((select auth.uid()) = owner_id and (select auth.jwt()->>'is_anonymous') is distinct from 'true');

create function public.rpn_list_workspaces()
returns table (id uuid, title text, theme text, created_at timestamptz)
language sql stable security invoker set search_path = ''
as $$
    select w.id, w.title, w.theme, w.created_at
    from rpn_cloud.workspaces as w
    where w.owner_id = (select auth.uid())
    order by w.created_at, w.id;
$$;

create function public.rpn_create_workspace(workspace_title text)
returns table (id uuid, title text, theme text, created_at timestamptz)
language plpgsql security invoker set search_path = ''
as $$
declare
    actor uuid := auth.uid();
    chosen_slot smallint;
begin
    if actor is null or auth.jwt()->>'is_anonymous' = 'true' then
        raise exception using errcode = '42501', message = 'Authentication required.';
    end if;
    workspace_title := pg_catalog.btrim(workspace_title);
    if workspace_title is null or pg_catalog.char_length(workspace_title) not between 1 and 100 then
        raise exception using errcode = '22023', message = 'Use a workspace title of 1 to 100 characters.';
    end if;

    -- The unique constraint enforces the cap even for concurrent requests.
    for chosen_slot in 1..3 loop
        return query insert into rpn_cloud.workspaces as w (owner_id, slot, title)
            values (actor, chosen_slot, workspace_title)
            on conflict (owner_id, slot) do nothing
            returning w.id, w.title, w.theme, w.created_at;
        if found then return; end if;
    end loop;
    raise exception using errcode = 'P0001', message = 'Workspace quota reached.';
end;
$$;

create function public.rpn_update_workspace(workspace_id uuid, workspace_title text, workspace_theme text)
returns table (id uuid, title text, theme text, created_at timestamptz)
language sql volatile security invoker set search_path = ''
as $$
    update rpn_cloud.workspaces as w
    set title = pg_catalog.btrim(workspace_title), theme = workspace_theme
    where w.id = workspace_id and w.owner_id = (select auth.uid())
    returning w.id, w.title, w.theme, w.created_at;
$$;

create function public.rpn_delete_workspace(workspace_id uuid)
returns boolean
language sql volatile security invoker set search_path = ''
as $$
    with removed as (
        delete from rpn_cloud.workspaces as w
        where w.id = workspace_id and w.owner_id = (select auth.uid())
        returning w.id
    )
    select exists (select 1 from removed);
$$;

revoke execute on function public.rpn_list_workspaces(), public.rpn_create_workspace(text),
    public.rpn_update_workspace(uuid, text, text), public.rpn_delete_workspace(uuid)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_list_workspaces(), public.rpn_create_workspace(text),
    public.rpn_update_workspace(uuid, text, text), public.rpn_delete_workspace(uuid)
    to authenticated;

commit;
