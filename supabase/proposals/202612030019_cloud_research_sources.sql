-- Read-only research snapshots. Invoker grants and existing workspace RLS remain in effect.
begin;

create function public.rpn_cloud_research_catalogue(corpus_id uuid)
returns table (id text, document_id uuid, filename text, title text, authors text, doi text,
               page_count int, provenance text, created_at timestamptz)
language sql stable security invoker set search_path = '' as $$
    select p.id, p.private_document_id, p.filename, p.title, p.authors, p.doi,
        p.page_count, p.provenance, p.created_at
    from rpn_cloud.papers p where p.workspace_id = corpus_id
    order by p.created_at desc, p.id limit 25;
$$;

create function public.rpn_cloud_reporting_sources(corpus_id uuid, source_id text)
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    select s.id, s.paper_id, s.page, s.bbox, s.section, s.kind, left(s.quote, 500),
        p.provenance, p.private_document_id
    from rpn_cloud.passages s
    join rpn_cloud.papers p on p.workspace_id = s.workspace_id and p.id = s.paper_id
    where s.workspace_id = corpus_id and s.paper_id = source_id and p.provenance = 'server_verified'
    order by s.page, s.ordinal limit 241;
$$;

create function public.rpn_search_selected_evidence(corpus_id uuid, query_text text, source_ids uuid[])
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    with phrase as (select websearch_to_tsquery('english'::regconfig, left(query_text, 300)) as terms)
    select s.id, s.paper_id, s.page, s.bbox, s.section, s.kind, s.quote, p.provenance, p.private_document_id
    from rpn_cloud.passages s
    join rpn_cloud.papers p on p.workspace_id = s.workspace_id and p.id = s.paper_id
    cross join phrase
    where s.workspace_id = corpus_id and length(query_text) between 1 and 300
        and cardinality(source_ids) between 1 and 16 and p.private_document_id = any(source_ids)
        and to_tsvector('english'::regconfig, s.quote) @@ phrase.terms
    order by ts_rank_cd(to_tsvector('english'::regconfig, s.quote), phrase.terms) desc, s.id
    limit 8;
$$;

revoke all on function public.rpn_cloud_research_catalogue(uuid),
    public.rpn_cloud_reporting_sources(uuid,text),
    public.rpn_search_selected_evidence(uuid,text,uuid[]) from public, anon, authenticated, service_role;
grant execute on function public.rpn_cloud_research_catalogue(uuid),
    public.rpn_cloud_reporting_sources(uuid,text),
    public.rpn_search_selected_evidence(uuid,text,uuid[]) to authenticated;

commit;
