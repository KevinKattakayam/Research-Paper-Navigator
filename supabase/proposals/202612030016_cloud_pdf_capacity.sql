-- Candidate bounded capacity increase. Existing IDs, queue leases and deletion remain valid.
begin;
alter table rpn_cloud.private_pdfs drop constraint private_pdfs_quota_slot_check;
alter table rpn_cloud.private_pdfs drop constraint private_pdfs_check;
alter table rpn_cloud.private_pdfs add check (quota_slot between 1 and 64);
alter table rpn_cloud.private_pdfs add check (
    (content is null and quota_slot is null and deleted_at is not null)
    or (quota_slot is not null and deleted_at is null and content is not null
        and octet_length(content) between 5 and 10485760
        and substring(content from 1 for 5) = decode('255044462d', 'hex'))
);

create or replace function public.rpn_private_pdf_put(actor_id uuid, actor_session uuid, corpus_id uuid, payload text)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
    document uuid;
    bytes bytea;
    candidate smallint;
    account_count bigint;
    account_bytes bigint;
begin
    -- Serialize per-account and per-workspace allocation. The foreign key protects deletion.
    perform pg_advisory_xact_lock(hashtextextended('rpn_private_pdf_user:' || actor_id::text, 0));
    perform pg_advisory_xact_lock(hashtextextended('rpn_private_pdf:' || corpus_id::text, 0));
    perform 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session);
    if not found then return null; end if;
    if payload is null or length(payload) > 13981016 then
        raise exception using errcode = '22023', message = 'PDF exceeds its size limit.';
    end if;
    bytes := decode(payload, 'base64');
    if octet_length(bytes) not between 5 and 10485760 then
        raise exception using errcode = '22023', message = 'PDF exceeds its size limit.';
    end if;

    -- Serialize capacity reservations across workspaces. Deletion only releases bytes.
    perform pg_advisory_xact_lock(hashtextextended('rpn_private_pdf_global_capacity', 0));
    if pg_database_size(current_database()) >= 325000000 then
        raise exception using errcode = 'P0001', message = 'PDF database headroom reached.';
    end if;
    select count(*), coalesce(sum(octet_length(p.content)), 0) into account_count, account_bytes
    from rpn_cloud.private_pdfs p join rpn_cloud.workspaces w on w.id = p.workspace_id
    where w.owner_id = actor_id and p.quota_slot is not null;
    if account_count >= 16 or account_bytes + octet_length(bytes) > 50331648 then
        raise exception using errcode = 'P0001', message = 'Account PDF quota reached.';
    end if;
    if (select coalesce(sum(octet_length(p.content)), 0) from rpn_cloud.private_pdfs p
        where p.quota_slot is not null) + octet_length(bytes) > 134217728 then
        raise exception using errcode = 'P0001', message = 'PDF storage quota reached.';
    end if;
    -- Drop only this workspace's expired tombstones. UUIDs are never client-supplied or reused.
    delete from rpn_cloud.private_pdfs p
    where p.workspace_id = corpus_id and p.deleted_at < now() - interval '1 day';
    if (select count(*) from rpn_cloud.private_pdfs p where p.workspace_id = corpus_id) >= 64 then
        raise exception using errcode = 'P0001', message = 'PDF lifecycle quota reached.';
    end if;
    for candidate in 1..64 loop
        insert into rpn_cloud.private_pdfs as p (workspace_id, quota_slot, content)
        values (corpus_id, candidate, bytes) on conflict (quota_slot) do nothing returning p.id into document;
        if found then return document; end if;
    end loop;
    raise exception using errcode = 'P0001', message = 'PDF storage quota reached.';
end;
$$;

create or replace function public.rpn_enqueue_private_pdf(actor_id uuid, actor_session uuid, corpus_id uuid, payload text)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
    payload_hash text;
    target uuid;
begin
    if not exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id)
        or not rpn_cloud.private_pdf_active_session(actor_id, actor_session) then
        return null;
    end if;
    if payload is null or length(payload) > 13981016 then
        raise exception using errcode = '22023', message = 'PDF exceeds its size limit.';
    end if;
    payload_hash := encode(sha256(decode(payload, 'base64')), 'hex');
    -- Separate namespace from the existing account/workspace allocation locks.
    perform pg_advisory_xact_lock(hashtextextended('rpn_ingestion:' || corpus_id::text, 0));
    select j.document_id into target
    from rpn_cloud.private_pdf_jobs j join rpn_cloud.private_pdfs p on p.id = j.document_id
    where j.workspace_id = corpus_id and j.source_hash = payload_hash and p.deleted_at is null
    for update of p;
    if found then return target; end if;

    target := public.rpn_private_pdf_put(actor_id, actor_session, corpus_id, payload);
    if target is null then return null; end if;
    insert into rpn_cloud.private_pdf_jobs (document_id,workspace_id,actor_id,actor_session,source_hash)
    values (target,corpus_id,actor_id,actor_session,payload_hash);
    return target;
end;
$$;

commit;
