-- Consented embedding storage and retrieval for selected, source-verified workspace PDFs.
-- Existing fixture-vector RPCs remain available for compatibility.
begin;

alter table rpn_cloud.fixture_vectors
    add column external_consent_at timestamptz,
    add column external_consent_version text,
    add constraint fixture_vectors_consent_pair check (
        (external_consent_at is null) = (external_consent_version is null)
        and (external_consent_version is null or external_consent_version = 'gemini-free-tier-2026-12')
    );

create function public.rpn_store_workspace_vector(
    actor_id uuid, actor_session uuid, corpus_id uuid, source_id text, vector real[], external_consent boolean)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
    if external_consent is distinct from true
        or not rpn_cloud.private_pdf_active_session(actor_id, actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id) then
        return false;
    end if;
    if vector is null or cardinality(vector) <> 768 or exists (
        select 1 from unnest(vector) as x(value) where value is null or value not between -1 and 1
    ) then
        return false;
    end if;
    -- Serialize growth of the shared consented index across workspaces.
    perform pg_advisory_xact_lock(726746902);
    if (select count(*) from rpn_cloud.fixture_vectors v where v.external_consent_at is not null) >= 4096
        and not exists (select 1 from rpn_cloud.fixture_vectors v where v.workspace_id = corpus_id
                        and v.citation_id = source_id and v.external_consent_at is not null) then
        return false;
    end if;
    if (select count(*) from rpn_cloud.fixture_vectors v where v.workspace_id = corpus_id) >= 64
        and not exists (select 1 from rpn_cloud.fixture_vectors v
                        where v.workspace_id = corpus_id and v.citation_id = source_id) then
        return false;
    end if;
    insert into rpn_cloud.fixture_vectors
        (workspace_id,citation_id,profile,embedding,external_consent_at,external_consent_version)
    select p.workspace_id,p.id,'gemini-embedding-2:768:retrieval-v1',vector,
        clock_timestamp(),'gemini-free-tier-2026-12'
    from rpn_cloud.passages p
    join rpn_cloud.papers d on d.workspace_id = p.workspace_id and d.id = p.paper_id
    where p.workspace_id = corpus_id and p.id = source_id and p.page_count between 1 and 24
        and d.provenance = 'server_verified' and d.private_document_id is not null
    on conflict (workspace_id,citation_id,profile) do update set
        embedding = excluded.embedding,
        external_consent_at = excluded.external_consent_at,
        external_consent_version = excluded.external_consent_version;
    return found;
end;
$$;

create function public.rpn_search_workspace_vectors(
    actor_id uuid, actor_session uuid, corpus_id uuid, vector real[], source_documents uuid[])
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    select p.id, p.paper_id, p.page, p.bbox, p.section, p.kind, p.quote,
        d.provenance, d.private_document_id
    from rpn_cloud.fixture_vectors v
    join rpn_cloud.workspaces w on w.id = v.workspace_id
    join rpn_cloud.passages p on p.workspace_id = v.workspace_id and p.id = v.citation_id
    join rpn_cloud.papers d on d.workspace_id = p.workspace_id and d.id = p.paper_id
    where w.id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session)
        and cardinality(vector) = 768
        and array_position(source_documents, null) is null
        and cardinality(source_documents) between 1 and 16
        and d.private_document_id = any(source_documents)
        and d.provenance = 'server_verified'
        and v.profile = 'gemini-embedding-2:768:retrieval-v1'
        and v.external_consent_at is not null
    order by (select sum(x * y) from unnest(v.embedding,vector) as pair(x,y)) desc, p.id
    limit 8;
$$;

revoke all on function public.rpn_store_workspace_vector(uuid,uuid,uuid,text,real[],boolean),
    public.rpn_search_workspace_vectors(uuid,uuid,uuid,real[],uuid[]) from public, anon, authenticated, service_role;
grant execute on function public.rpn_store_workspace_vector(uuid,uuid,uuid,text,real[],boolean),
    public.rpn_search_workspace_vectors(uuid,uuid,uuid,real[],uuid[]) to service_role;

commit;
