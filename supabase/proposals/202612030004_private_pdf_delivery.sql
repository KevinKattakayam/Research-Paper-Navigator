-- Candidate migration. Validate in staging before enabling the application routes.
begin;

do $$
begin
    if exists (select 1 from storage.objects where bucket_id = 'rpn-staging-pdfs') then
        raise exception 'Clean the pilot Storage bucket through its API before cutover.';
    end if;
end
$$;

-- Retain the old policies for audit, but deny all browser roles for the pilot bucket.
create policy rpn_staging_backend_only on storage.objects as restrictive
    for all to anon, authenticated
    using (bucket_id <> 'rpn-staging-pdfs')
    with check (bucket_id <> 'rpn-staging-pdfs');

create table rpn_cloud.private_pdfs (
    workspace_id uuid not null references rpn_cloud.workspaces(id) on delete cascade,
    id uuid primary key default pg_catalog.gen_random_uuid(),
    quota_slot smallint unique check (quota_slot between 1 and 8),
    content bytea,
    deleted_at timestamptz,
    check ((content is null and quota_slot is null and deleted_at is not null)
        or (quota_slot is not null and deleted_at is null and content is not null
        and octet_length(content) between 5 and 2097152
        and substring(content from 1 for 5) = decode('255044462d', 'hex')))
);
create index private_pdfs_workspace on rpn_cloud.private_pdfs(workspace_id);
alter table rpn_cloud.private_pdfs enable row level security;
alter table rpn_cloud.private_pdfs force row level security;
revoke all on rpn_cloud.private_pdfs from public, anon, authenticated, service_role;
grant usage on schema rpn_cloud to service_role;

-- The managed Auth table is RLS protected. Expose only a boolean to the backend role.
create function rpn_cloud.private_pdf_active_session(actor_id uuid, actor_session uuid)
returns boolean language sql stable security definer set search_path = '' as $$
    select exists (select 1 from auth.sessions s where s.id = actor_session and s.user_id = actor_id);
$$;
alter function rpn_cloud.private_pdf_active_session(uuid, uuid) owner to postgres;
revoke all on function rpn_cloud.private_pdf_active_session(uuid, uuid)
    from public, anon, authenticated, service_role;
grant execute on function rpn_cloud.private_pdf_active_session(uuid, uuid) to service_role;
grant select on rpn_cloud.workspaces to service_role;
grant select, insert, update, delete on rpn_cloud.private_pdfs to service_role;

create function public.rpn_private_pdf_put(actor_id uuid, actor_session uuid, corpus_id uuid, payload text)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
    document uuid;
    bytes bytea;
    candidate smallint;
begin
    -- Serialize this workspace's lifecycle quota. The foreign key protects workspace deletion.
    perform pg_advisory_xact_lock(hashtextextended('rpn_private_pdf:' || corpus_id::text, 0));
    perform 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session);
    if not found then return null; end if;
    if payload is null or length(payload) > 2796204 then
        raise exception using errcode = '22023', message = 'PDF exceeds its size limit.';
    end if;
    bytes := decode(payload, 'base64');
    -- Drop only this workspace's expired tombstones. UUIDs are never client-supplied or reused.
    delete from rpn_cloud.private_pdfs p
    where p.workspace_id = corpus_id and p.deleted_at < now() - interval '1 day';
    if (select count(*) from rpn_cloud.private_pdfs p where p.workspace_id = corpus_id) >= 64 then
        raise exception using errcode = 'P0001', message = 'PDF lifecycle quota reached.';
    end if;
    for candidate in 1..8 loop
        insert into rpn_cloud.private_pdfs as p (workspace_id, quota_slot, content)
        values (corpus_id, candidate, bytes) on conflict (quota_slot) do nothing returning p.id into document;
        if found then return document; end if;
    end loop;
    raise exception using errcode = 'P0001', message = 'PDF storage quota reached.';
end;
$$;

create function public.rpn_private_pdf_read(actor_id uuid, actor_session uuid, corpus_id uuid, document_id uuid)
returns text language sql stable security invoker set search_path = '' as $$
    select encode(p.content, 'base64')
    from rpn_cloud.private_pdfs p join rpn_cloud.workspaces w on w.id = p.workspace_id
    where p.id = document_id and w.id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session) and p.deleted_at is null;
$$;

create function public.rpn_private_pdf_delete(actor_id uuid, actor_session uuid, corpus_id uuid, document_id uuid)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
    update rpn_cloud.private_pdfs p set content = null, quota_slot = null, deleted_at = now()
    from rpn_cloud.workspaces w
    where p.id = document_id and w.id = corpus_id and p.workspace_id = w.id
        and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session) and p.deleted_at is null;
    if found then return true; end if;
    return exists (select 1 from rpn_cloud.private_pdfs p join rpn_cloud.workspaces w on w.id = p.workspace_id
                   where p.id = document_id and p.workspace_id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session));
end;
$$;

revoke all on function public.rpn_private_pdf_put(uuid,uuid,uuid,text),
    public.rpn_private_pdf_read(uuid,uuid,uuid,uuid), public.rpn_private_pdf_delete(uuid,uuid,uuid,uuid)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_private_pdf_put(uuid,uuid,uuid,text),
    public.rpn_private_pdf_read(uuid,uuid,uuid,uuid), public.rpn_private_pdf_delete(uuid,uuid,uuid,uuid)
    to service_role;
commit;
