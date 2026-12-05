begin;

create table rpn_cloud.bge_vectors (
    workspace_id uuid not null,
    citation_id text not null,
    embedding real[] not null check (array_ndims(embedding) = 1 and cardinality(embedding) = 768
        and array_position(embedding, null) is null),
    -- This namespace is exclusively BGE Base v1.5, CLS pooling and chunking v1.
    consent_at timestamptz not null default clock_timestamp(),
    primary key (workspace_id, citation_id),
    foreign key (workspace_id, citation_id) references rpn_cloud.passages(workspace_id, id) on delete cascade
);

create table rpn_cloud.bge_usage (
    actor_id uuid not null,
    reserved_at timestamptz not null,
    units int not null check (units between 1 and 24000)
);
create index bge_usage_window on rpn_cloud.bge_usage(reserved_at);
create table rpn_cloud.bge_revocations (
    workspace_id uuid not null,
    paper_id text not null,
    revoked_at timestamptz not null,
    primary key (workspace_id,paper_id),
    foreign key (workspace_id,paper_id) references rpn_cloud.papers(workspace_id,id) on delete cascade
);

alter table rpn_cloud.bge_vectors enable row level security;
alter table rpn_cloud.bge_vectors force row level security;
alter table rpn_cloud.bge_usage enable row level security;
alter table rpn_cloud.bge_usage force row level security;
alter table rpn_cloud.bge_revocations enable row level security;
alter table rpn_cloud.bge_revocations force row level security;
revoke all on rpn_cloud.bge_vectors, rpn_cloud.bge_usage, rpn_cloud.bge_revocations from public, anon, authenticated, service_role;
grant select, insert, delete on rpn_cloud.bge_vectors, rpn_cloud.bge_usage to service_role;
grant select, insert, update on rpn_cloud.bge_revocations to service_role;

create function rpn_cloud.bge_owner(actor_id uuid, actor_session uuid, corpus_id uuid)
returns boolean language sql stable security invoker set search_path = '' as $$
    select rpn_cloud.private_pdf_active_session(actor_id, actor_session)
        and exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id);
$$;

create function public.rpn_bge_reserve(actor_id uuid, actor_session uuid, corpus_id uuid, units int)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
    instant timestamptz;
    today timestamptz;
begin
    if rpn_cloud.bge_owner(actor_id, actor_session, corpus_id) is not true
        or units is null or units not between 1 and 24000 then return false; end if;
    perform pg_advisory_xact_lock(726746906);
    instant := clock_timestamp();
    today := date_trunc('day', instant, 'UTC');
    delete from rpn_cloud.bge_usage u where u.reserved_at < today - interval '1 day';
    if (select count(*) from rpn_cloud.bge_usage u where u.reserved_at > instant - interval '1 minute') >= 8
        or (select count(*) from rpn_cloud.bge_usage u where u.reserved_at > instant - interval '1 minute'
            and u.actor_id = rpn_bge_reserve.actor_id) >= 2
        or (select count(*) from rpn_cloud.bge_usage u where u.reserved_at >= today
            and u.actor_id = rpn_bge_reserve.actor_id) >= 24
        or (select coalesce(sum(u.units),0) from rpn_cloud.bge_usage u where u.reserved_at >= today
            and u.actor_id = rpn_bge_reserve.actor_id) + units > 96000
        or (select coalesce(sum(u.units),0) from rpn_cloud.bge_usage u where u.reserved_at >= today) + units > 480000
        then return false; end if;
    insert into rpn_cloud.bge_usage values (actor_id, instant, units);
    return true;
end;
$$;

create function public.rpn_bge_document_sources(actor_id uuid, actor_session uuid, corpus_id uuid, target uuid)
returns jsonb language sql stable security invoker set search_path = '' as $$
    with paper as (
        select p.id from rpn_cloud.papers p
        where p.workspace_id = corpus_id and p.private_document_id = target and p.provenance = 'server_verified'
            and rpn_cloud.bge_owner(actor_id, actor_session, corpus_id)
    ), anchors as (
        select p.*, row_number() over (partition by p.page order by
            case when p.quote ~ '[0-9]' or coalesce(p.section,'') ~* 'abstract|method|results|discussion' then 0 else 1 end,
            abs(char_length(p.quote) - 340), p.ordinal) as choice
        from rpn_cloud.passages p join paper d on p.paper_id = d.id
        where p.workspace_id = corpus_id and p.kind = 'text' and char_length(p.quote) >= 45
            and coalesce(p.section,'') !~* 'references|bibliography|works cited'
    ), chunks as (
        select a.id, a.page, a.ordinal, a.choice,
            concat_ws(E'\n', left(a.section,100), left(a.quote,480), left(n.quote,220)) as chunk
        from anchors a
        left join rpn_cloud.passages n on n.workspace_id = a.workspace_id and n.paper_id = a.paper_id
            and n.page = a.page and n.ordinal = a.ordinal + 1
            and n.section is not distinct from a.section and n.kind = 'text'
        where a.choice <= 2 order by a.choice, a.page, a.ordinal limit 48
    )
    select case when not exists (select from paper) then null else jsonb_build_object(
        'started_at', statement_timestamp(),
        'indexed', (select count(*) from rpn_cloud.bge_vectors v
                    join rpn_cloud.passages p on p.workspace_id=v.workspace_id and p.id=v.citation_id
                    join paper d on d.id=p.paper_id where v.workspace_id=corpus_id),
        'sources', coalesce((select jsonb_agg(jsonb_build_object('id',id,'text',chunk)
                    order by choice,page,ordinal) from chunks), '[]'::jsonb)) end;
$$;

create function public.rpn_bge_store(actor_id uuid, actor_session uuid, corpus_id uuid, target uuid,
    vectors jsonb, started_at timestamptz, external_consent boolean)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
    inserted_count int;
    source_count int;
begin
    if external_consent is distinct from true or rpn_cloud.bge_owner(actor_id, actor_session, corpus_id) is not true
        or jsonb_typeof(vectors) is distinct from 'object' then return false; end if;
    select count(*) into source_count from jsonb_object_keys(vectors);
    if source_count not between 1 and 48 then return false; end if;
    perform pg_advisory_xact_lock(726746904);
    if started_at is null or exists (
            select from rpn_cloud.bge_revocations r join rpn_cloud.papers d
            on d.workspace_id=r.workspace_id and d.id=r.paper_id
            where d.workspace_id=corpus_id and d.private_document_id=target and r.revoked_at >= started_at)
        or (select count(*) from rpn_cloud.bge_vectors v where v.workspace_id = corpus_id) + source_count > 192
        or (select count(*) from rpn_cloud.bge_vectors) + source_count > 4096 then return false; end if;

    insert into rpn_cloud.bge_vectors(workspace_id,citation_id,embedding)
    select p.workspace_id,p.id,array(select x::real from jsonb_array_elements_text(item.value) as x)
    from jsonb_each(vectors) item
    join rpn_cloud.passages p on p.workspace_id = corpus_id and p.id = item.key
    join rpn_cloud.papers d on d.workspace_id = p.workspace_id and d.id = p.paper_id
        and d.private_document_id = target and d.provenance = 'server_verified'
    where p.kind = 'text'
        and jsonb_array_length(item.value) = 768
        and not exists (select from jsonb_array_elements(item.value) e
                        where jsonb_typeof(e) <> 'number' or (e::text)::numeric not between -1 and 1)
    on conflict do nothing;
    get diagnostics inserted_count = row_count;
    if inserted_count <> source_count then
        raise exception 'Embedding sources changed or were already indexed' using errcode = 'P0002';
    end if;
    return true;
end;
$$;

create function public.rpn_bge_index_state(actor_id uuid, actor_session uuid, corpus_id uuid, source_documents uuid[])
returns int language sql stable security invoker set search_path = '' as $$
    select count(*)::int
    from rpn_cloud.bge_vectors v
    join rpn_cloud.passages p on p.workspace_id=v.workspace_id and p.id=v.citation_id
    join rpn_cloud.papers d on d.workspace_id=p.workspace_id and d.id=p.paper_id
    where p.workspace_id=corpus_id and d.private_document_id=any(source_documents)
        and cardinality(source_documents) between 1 and 16
        and rpn_cloud.bge_owner(actor_id,actor_session,corpus_id);
$$;

create function public.rpn_bge_remove(actor_id uuid, actor_session uuid, corpus_id uuid, target uuid)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
    owned_id text;
begin
    perform pg_advisory_xact_lock(726746904);
    select id into owned_id from rpn_cloud.papers where workspace_id=corpus_id and private_document_id=target
        and rpn_cloud.bge_owner(actor_id,actor_session,corpus_id);
    if owned_id is null then return false; end if;
    insert into rpn_cloud.bge_revocations values (corpus_id,owned_id,clock_timestamp())
    on conflict (workspace_id,paper_id) do update set revoked_at=excluded.revoked_at;
    delete from rpn_cloud.bge_vectors v using rpn_cloud.passages p
    where v.workspace_id=corpus_id and p.workspace_id=v.workspace_id and p.id=v.citation_id
        and p.paper_id=owned_id;
    return true;
end;
$$;

create function public.rpn_bge_search(actor_id uuid, actor_session uuid, corpus_id uuid,
    vector real[], source_documents uuid[])
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    select p.id,p.paper_id,p.page,p.bbox,p.section,p.kind,p.quote,d.provenance,d.private_document_id
    from rpn_cloud.bge_vectors v
    join rpn_cloud.passages p on p.workspace_id=v.workspace_id and p.id=v.citation_id
    join rpn_cloud.papers d on d.workspace_id=p.workspace_id and d.id=p.paper_id
    where p.workspace_id=corpus_id and d.private_document_id=any(source_documents)
        and cardinality(source_documents) between 1 and 16 and cardinality(vector) = 768
        and rpn_cloud.bge_owner(actor_id,actor_session,corpus_id)
    order by (select sum(x * y) from unnest(v.embedding,vector) as pair(x,y)) desc, p.id
    limit 8;
$$;

revoke all on function rpn_cloud.bge_owner(uuid,uuid,uuid),
    public.rpn_bge_reserve(uuid,uuid,uuid,int), public.rpn_bge_document_sources(uuid,uuid,uuid,uuid),
    public.rpn_bge_store(uuid,uuid,uuid,uuid,jsonb,timestamptz,boolean), public.rpn_bge_index_state(uuid,uuid,uuid,uuid[]),
    public.rpn_bge_remove(uuid,uuid,uuid,uuid), public.rpn_bge_search(uuid,uuid,uuid,real[],uuid[])
    from public, anon, authenticated, service_role;
grant execute on function rpn_cloud.bge_owner(uuid,uuid,uuid),
    public.rpn_bge_reserve(uuid,uuid,uuid,int), public.rpn_bge_document_sources(uuid,uuid,uuid,uuid),
    public.rpn_bge_store(uuid,uuid,uuid,uuid,jsonb,timestamptz,boolean), public.rpn_bge_index_state(uuid,uuid,uuid,uuid[]),
    public.rpn_bge_remove(uuid,uuid,uuid,uuid), public.rpn_bge_search(uuid,uuid,uuid,real[],uuid[])
    to service_role;
notify pgrst, 'reload schema';
commit;
