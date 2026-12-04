-- Durable ingestion candidate. Apply only after production-host parser confinement acceptance.
begin;
create table rpn_cloud.private_pdf_jobs (
    document_id uuid primary key,
    workspace_id uuid not null,
    actor_id uuid not null,
    actor_session uuid not null,
    source_hash text not null check (source_hash ~ '^[a-f0-9]{64}$'),
    state text not null default 'queued' check (state in ('queued','processing','ready','failed')),
    attempts smallint not null default 0 check (attempts between 0 and 3),
    lease_id uuid,
    lease_until timestamptz,
    updated_at timestamptz not null default now(),
    foreign key (workspace_id, document_id) references rpn_cloud.private_pdfs(workspace_id, id) on delete cascade,
    unique (workspace_id, source_hash),
    check ((state = 'processing' and lease_id is not null and lease_until is not null)
        or (state <> 'processing' and lease_id is null and lease_until is null))
);
alter table rpn_cloud.private_pdf_jobs enable row level security;
alter table rpn_cloud.private_pdf_jobs force row level security;
revoke all on rpn_cloud.private_pdf_jobs from public, anon, authenticated, service_role;
grant select, insert, update, delete on rpn_cloud.private_pdf_jobs to service_role;

create function public.rpn_enqueue_private_pdf(actor_id uuid, actor_session uuid, corpus_id uuid, payload text)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
    payload_hash text;
    target uuid;
begin
    if not exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id)
        or not rpn_cloud.private_pdf_active_session(actor_id, actor_session) then
        return null;
    end if;
    if payload is null or length(payload) > 2796204 then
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

create function public.rpn_claim_private_pdf_ingestion()
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
    claimed rpn_cloud.private_pdf_jobs;
begin
    update rpn_cloud.private_pdf_jobs j set state = 'failed', lease_id = null, lease_until = null, updated_at = now()
    where j.state = 'processing' and j.lease_until <= now() and j.attempts = 3;
    with candidate as (
        select j.document_id from rpn_cloud.private_pdf_jobs j
        where (j.state = 'queued' or (j.state = 'processing' and j.lease_until <= now()))
          and j.attempts < 3
        order by j.updated_at, j.document_id limit 1 for update skip locked
    )
    update rpn_cloud.private_pdf_jobs j
    set state = 'processing', attempts = j.attempts + 1, lease_id = gen_random_uuid(),
        lease_until = now() + interval '45 seconds', updated_at = now()
    from candidate where j.document_id = candidate.document_id returning j.* into claimed;
    if not found then return null; end if;
    return jsonb_build_object('document',claimed.document_id,'workspace',claimed.workspace_id,
        'actor',claimed.actor_id,'session',claimed.actor_session,'lease',claimed.lease_id);
end;
$$;

create function public.rpn_finish_private_pdf_ingestion(target uuid, lease uuid, evidence jsonb)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
    job rpn_cloud.private_pdf_jobs;
    next_state text;
begin
    -- Both publication and deletion lock the PDF first, then touch its job.
    perform 1 from rpn_cloud.private_pdfs p where p.id = target and p.deleted_at is null for update;
    if not found then return false; end if;
    select * into job from rpn_cloud.private_pdf_jobs j
    where j.document_id = target and j.state = 'processing' and j.lease_id = lease and j.lease_until > now()
    for update;
    if not found then return false; end if;
    if evidence is null then
        next_state := case when job.attempts < 3 then 'queued' else 'failed' end;
    elsif public.rpn_publish_private_pdf_evidence(job.actor_id, job.actor_session, job.workspace_id, target, evidence)
        is null then
        next_state := 'failed';
    else
        next_state := 'ready';
    end if;
    update rpn_cloud.private_pdf_jobs j set state = next_state, lease_id = null, lease_until = null, updated_at = now()
    where j.document_id = target;
    return true;
end;
$$;

create function public.rpn_private_pdf_ingestion_status(actor_id uuid, actor_session uuid, corpus_id uuid)
returns jsonb language sql stable security invoker set search_path = '' as $$
    select coalesce((
        select jsonb_agg(jsonb_build_object('document',j.document_id,'state',j.state,'attempts',j.attempts)
            order by j.updated_at,j.document_id)
        from rpn_cloud.private_pdf_jobs j where j.workspace_id = w.id
    ), '[]'::jsonb)
    from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session);
$$;

create function rpn_cloud.erase_private_pdf_job()
returns trigger language plpgsql security invoker set search_path = '' as $$
begin
    delete from rpn_cloud.private_pdf_jobs where document_id = new.id and workspace_id = new.workspace_id;
    return new;
end;
$$;
revoke all on function rpn_cloud.erase_private_pdf_job() from public, anon, authenticated;
create trigger private_pdf_job_erase after update of deleted_at on rpn_cloud.private_pdfs
    for each row when (old.deleted_at is null and new.deleted_at is not null)
    execute function rpn_cloud.erase_private_pdf_job();

revoke all on function public.rpn_enqueue_private_pdf(uuid,uuid,uuid,text), public.rpn_claim_private_pdf_ingestion(),
    public.rpn_finish_private_pdf_ingestion(uuid,uuid,jsonb), public.rpn_private_pdf_ingestion_status(uuid,uuid,uuid)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_enqueue_private_pdf(uuid,uuid,uuid,text), public.rpn_claim_private_pdf_ingestion(),
    public.rpn_finish_private_pdf_ingestion(uuid,uuid,jsonb), public.rpn_private_pdf_ingestion_status(uuid,uuid,uuid)
    to service_role;
commit;
