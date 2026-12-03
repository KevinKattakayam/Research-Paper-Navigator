-- Candidate vector store for explicitly approved, authored fixture passages.
begin;
create table rpn_cloud.fixture_vectors (
    workspace_id uuid not null,
    citation_id text not null,
    profile text not null check (profile = 'gemini-embedding-2:768:retrieval-v1'),
    embedding real[] not null check (array_ndims(embedding) = 1 and cardinality(embedding) = 768
        and array_position(embedding, null) is null),
    primary key (workspace_id, citation_id, profile),
    foreign key (workspace_id, citation_id) references rpn_cloud.passages(workspace_id, id) on delete cascade
);
alter table rpn_cloud.fixture_vectors enable row level security;
alter table rpn_cloud.fixture_vectors force row level security;
revoke all on rpn_cloud.fixture_vectors from public, anon, authenticated, service_role;
grant select, insert, update on rpn_cloud.fixture_vectors to service_role;
grant select on rpn_cloud.passages to service_role;

create function rpn_cloud.external_fixture_paper(paper_id text, provenance text)
returns boolean language sql immutable strict set search_path = '' as $$
    select provenance = 'authored_fixture' or (
        provenance = 'server_verified' and paper_id = 'c40829bf4e9a76917a10de5289b4a08fd33d766743307abff2e93e35b8b4bf07'
    );
$$;
revoke all on function rpn_cloud.external_fixture_paper(text,text) from public, anon, authenticated;
grant execute on function rpn_cloud.external_fixture_paper(text,text) to service_role;

create function public.rpn_store_fixture_vector(actor_id uuid, actor_session uuid, corpus_id uuid,
    source_id text, vector real[])
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
    if not rpn_cloud.private_pdf_active_session(actor_id, actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w
                       where w.id = corpus_id and w.owner_id = actor_id) then
        return false;
    end if;
    if vector is null or cardinality(vector) <> 768 or exists (
        select 1 from unnest(vector) as x(value) where value is null or value not between -1 and 1
    ) then
        return false;
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_fixture_vectors:' || corpus_id::text,0));
    if (select count(*) from rpn_cloud.fixture_vectors v where v.workspace_id = corpus_id) >= 64
        and not exists (select 1 from rpn_cloud.fixture_vectors v
                        where v.workspace_id = corpus_id and v.citation_id = source_id) then
        return false;
    end if;
    insert into rpn_cloud.fixture_vectors (workspace_id,citation_id,profile,embedding)
    select p.workspace_id,p.id,'gemini-embedding-2:768:retrieval-v1',vector
    from rpn_cloud.passages p join rpn_cloud.papers d on d.workspace_id = p.workspace_id and d.id = p.paper_id
    where p.workspace_id = corpus_id and p.id = source_id and rpn_cloud.external_fixture_paper(d.id,d.provenance)
    on conflict (workspace_id,citation_id,profile) do update set embedding = excluded.embedding;
    return found;
end;
$$;

create function public.rpn_search_fixture_vectors(actor_id uuid, actor_session uuid, corpus_id uuid, vector real[])
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    select p.id, p.paper_id, p.page, p.bbox, p.section, p.kind, p.quote,
        d.provenance, d.private_document_id
    from rpn_cloud.fixture_vectors v
    join rpn_cloud.workspaces w on w.id = v.workspace_id
    join rpn_cloud.passages p on p.workspace_id = v.workspace_id and p.id = v.citation_id
    join rpn_cloud.papers d on d.workspace_id = p.workspace_id and d.id = p.paper_id
    where w.id = corpus_id and w.owner_id = actor_id and rpn_cloud.external_fixture_paper(d.id,d.provenance)
        and v.profile = 'gemini-embedding-2:768:retrieval-v1'
        and cardinality(vector) = 768
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session)
    order by (select sum(x * y) from unnest(v.embedding,vector) as pair(x,y)) desc, p.id
    limit 8;
$$;
revoke all on function public.rpn_store_fixture_vector(uuid,uuid,uuid,text,real[]),
    public.rpn_search_fixture_vectors(uuid,uuid,uuid,real[]) from public, anon, authenticated, service_role;
grant execute on function public.rpn_store_fixture_vector(uuid,uuid,uuid,text,real[]),
    public.rpn_search_fixture_vectors(uuid,uuid,uuid,real[]) to service_role;
commit;
