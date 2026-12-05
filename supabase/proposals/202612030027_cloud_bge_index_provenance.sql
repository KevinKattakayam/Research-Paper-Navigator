begin;

-- Return exact indexed passage IDs so the application can compare the stored
-- vectors with the currently eligible candidates and the retrieval index state.
create or replace function public.rpn_bge_document_sources(actor_id uuid, actor_session uuid, corpus_id uuid, target uuid)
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
        'indexed_ids', coalesce((select jsonb_agg(v.citation_id order by v.citation_id)
                    from rpn_cloud.bge_vectors v
                    join rpn_cloud.passages p on p.workspace_id=v.workspace_id and p.id=v.citation_id
                    join paper d on d.id=p.paper_id where v.workspace_id=corpus_id), '[]'::jsonb),
        'sources', coalesce((select jsonb_agg(jsonb_build_object('id',id,'text',chunk)
                    order by choice,page,ordinal) from chunks), '[]'::jsonb)) end;
$$;

commit;
