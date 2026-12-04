-- Candidate follow-up. Preserve the existing eight slots and 2 MiB document limit.
begin;

create or replace function public.rpn_private_pdf_put(actor_id uuid, actor_session uuid, corpus_id uuid, payload text)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
    document uuid;
    bytes bytea;
    candidate smallint;
begin
    -- Serialize per-account and per-workspace allocation. The foreign key protects deletion.
    perform pg_advisory_xact_lock(hashtextextended('rpn_private_pdf_user:' || actor_id::text, 0));
    perform pg_advisory_xact_lock(hashtextextended('rpn_private_pdf:' || corpus_id::text, 0));
    perform 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session);
    if not found then return null; end if;
    if pg_database_size(current_database()) >= 350000000 then
        raise exception using errcode = 'P0001', message = 'PDF database headroom reached.';
    end if;
    if (select count(*) from rpn_cloud.private_pdfs p join rpn_cloud.workspaces w on w.id = p.workspace_id
        where w.owner_id = actor_id and p.quota_slot is not null) >= 2 then
        raise exception using errcode = 'P0001', message = 'Account PDF quota reached.';
    end if;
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

commit;
