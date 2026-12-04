-- Indexed, credential-free lexical retrieval. Ranking is PostgreSQL ts_rank_cd.
begin;
create index private_passages_english_fts on rpn_cloud.passages
using gin (to_tsvector('english'::regconfig, quote));

create function public.rpn_search_workspace_evidence(corpus_id uuid, query_text text, result_limit int default 8)
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    with phrase as (
        select websearch_to_tsquery('english'::regconfig, left(query_text, 300)) as terms
    )
    select s.id, s.paper_id, s.page, s.bbox, s.section, s.kind, s.quote, p.provenance, p.private_document_id
    from rpn_cloud.passages s
    join rpn_cloud.papers p on p.workspace_id = s.workspace_id and p.id = s.paper_id
    cross join phrase
    where s.workspace_id = corpus_id and length(query_text) between 1 and 300
        and to_tsvector('english'::regconfig, s.quote) @@ phrase.terms
    order by ts_rank_cd(to_tsvector('english'::regconfig, s.quote), phrase.terms) desc, s.id
    limit greatest(1, least(12, coalesce(result_limit, 8)));
$$;
revoke all on function public.rpn_search_workspace_evidence(uuid,text,integer)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_search_workspace_evidence(uuid,text,integer) to authenticated;
commit;
