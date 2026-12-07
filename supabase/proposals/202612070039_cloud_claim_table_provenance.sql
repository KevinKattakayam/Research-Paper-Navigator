begin;

-- Linked result evidence remains in the existing claim JSON record. All references
-- are checked against the owner's workspace and the root paper on save.
alter table rpn_cloud.claim_nodes
    drop constraint claim_nodes_workspace_id_citation_id_statement_key;
create unique index claim_result_identity on rpn_cloud.claim_nodes
    (workspace_id,citation_id,statement,coalesce(context->>'numerical_result',''));
create or replace function public.rpn_cloud_claim_graph(actor_id uuid, actor_session uuid, corpus_id uuid, operation text, options jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
    claim uuid;
    src uuid;
    dst uuid;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if operation = 'list' then
        return jsonb_build_object(
            'claims', coalesce((select jsonb_agg(jsonb_build_object(
                'id', c.id, 'citation_id', c.citation_id, 'statement', c.statement,
                'page', p.page, 'paper_id', p.paper_id, 'section', p.section, 'context', c.context,
                'reviews', coalesce((select jsonb_agg(jsonb_build_object(
                    'decision', r.decision, 'note', r.note, 'created_at', r.created_at) order by r.id desc)
                    from rpn_cloud.claim_reviews r where r.workspace_id=c.workspace_id and r.claim_id=c.id), '[]'::jsonb))
                order by c.created_at desc,c.id)
                from rpn_cloud.claim_nodes c join rpn_cloud.passages p
                    on p.workspace_id=c.workspace_id and p.id=c.citation_id
                where c.workspace_id=corpus_id), '[]'::jsonb),
            'edges', coalesce((select jsonb_agg(to_jsonb(e) - 'workspace_id' order by e.created_at desc,e.id)
                from rpn_cloud.claim_edges e where e.workspace_id=corpus_id), '[]'::jsonb));
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_claim_graph:' || corpus_id::text,0));
    if operation = 'save' then
        select c.id into claim from rpn_cloud.claim_nodes c where c.workspace_id=corpus_id
            and c.citation_id=options->>'citation_id' and c.statement=options->>'statement'
            and coalesce(c.context->>'numerical_result','')=coalesce(options->'context'->>'numerical_result','');
        if claim is not null then return jsonb_build_object('id',claim,'existing',true); end if;
        if (select count(*) from rpn_cloud.claim_nodes c where c.workspace_id=corpus_id) >= 60 then return null; end if;
        insert into rpn_cloud.claim_nodes(workspace_id,citation_id,statement,context)
        select corpus_id,p.id,options->>'statement',options->'context'
        from rpn_cloud.passages p join rpn_cloud.papers d on d.workspace_id=p.workspace_id and d.id=p.paper_id
        where p.workspace_id=corpus_id and p.id=options->>'citation_id' and d.provenance='server_verified'
            and p.kind='text' and strpos(p.quote,options->>'statement') > 0
            and jsonb_typeof(options->'context')='object'
            and not exists (
                select 1 from jsonb_each_text((options->'context') - '_provenance') pair
                left join rpn_cloud.passages fp on fp.workspace_id=corpus_id
                    and fp.id=coalesce(options->'context'->'_provenance'->'sources'->>pair.key,p.id)
                    and fp.paper_id=p.paper_id
                where char_length(pair.value) not between 1 and 160
                    or fp.id is null or strpos(fp.quote,pair.value)=0)
            and not exists (
                select 1 from jsonb_each_text(coalesce(options->'context'->'_provenance'->'table','{}'::jsonb)) link
                left join rpn_cloud.passages tp on tp.workspace_id=corpus_id
                    and tp.id=link.value and tp.paper_id=p.paper_id
                where tp.id is null or tp.page<>p.page)
        returning id into claim;
        if claim is null then return null; end if;
        return jsonb_build_object('id',claim,'existing',false);
    end if;
    if operation in ('review','remove') then
        claim := (options->>'claim_id')::uuid;
        if operation = 'remove' then
            delete from rpn_cloud.claim_nodes c where c.workspace_id=corpus_id and c.id=claim;
            return to_jsonb(found);
        end if;
        if (select count(*) from rpn_cloud.claim_reviews r where r.workspace_id=corpus_id and r.claim_id=claim) >= 12 then
            return null;
        end if;
        insert into rpn_cloud.claim_reviews(workspace_id,claim_id,decision,note)
        select corpus_id,c.id,options->>'decision',options->>'note'
        from rpn_cloud.claim_nodes c where c.workspace_id=corpus_id and c.id=claim;
        return to_jsonb(found);
    end if;
    if operation = 'link' then
        if (select count(*) from rpn_cloud.claim_edges e where e.workspace_id=corpus_id) >= 120 then return null; end if;
        src := (options->>'source_id')::uuid;
        dst := (options->>'target_id')::uuid;
        if src is null or dst is null or src=dst or (select count(*) from rpn_cloud.claim_nodes c
            where c.workspace_id=corpus_id and c.id in (src,dst)) <> 2 then return null; end if;
        insert into rpn_cloud.claim_edges(workspace_id,source_id,target_id,relationship,note)
        values(corpus_id,src,dst,options->>'relationship',options->>'note') on conflict do nothing;
        return to_jsonb(found);
    end if;
    return null;
end;
$$;

create function rpn_cloud.remove_claims_for_linked_passage()
returns trigger language plpgsql security invoker set search_path = '' as $$
begin
    delete from rpn_cloud.claim_nodes c
    where c.workspace_id=old.workspace_id
      and (
        exists (select 1 from jsonb_each_text(coalesce(c.context->'_provenance'->'sources','{}'::jsonb)) s
                where s.value=old.id)
        or exists (select 1 from jsonb_each_text(coalesce(c.context->'_provenance'->'table','{}'::jsonb)) t
                where t.value=old.id)
      );
    return old;
end;
$$;
revoke all on function rpn_cloud.remove_claims_for_linked_passage() from public, anon, authenticated;
create trigger claim_linked_passage_erasure before delete on rpn_cloud.passages
for each row execute function rpn_cloud.remove_claims_for_linked_passage();

create function public.rpn_cloud_table_page(corpus_id uuid, source_id text, pdf_page int)
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    select s.id,s.paper_id,s.page,s.bbox,s.section,s.kind,s.quote,p.provenance,p.private_document_id
    from rpn_cloud.passages s join rpn_cloud.papers p
      on p.workspace_id=s.workspace_id and p.id=s.paper_id
    where s.workspace_id=corpus_id and s.paper_id=source_id and s.page=pdf_page
      and pdf_page between 1 and 24 and p.provenance='server_verified'
    order by s.ordinal limit 500;
$$;
revoke all on function public.rpn_cloud_table_page(uuid,text,int) from public,anon,authenticated,service_role;
grant execute on function public.rpn_cloud_table_page(uuid,text,int) to authenticated,service_role;

create function public.rpn_cloud_table_context(corpus_id uuid, source_id text)
returns table (id text, paper_id text, page int, bbox double precision[], section text,
               kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    with anchors as (
        select s.ordinal from rpn_cloud.passages s
        where s.workspace_id=corpus_id and s.paper_id=source_id
          and s.quote ~* '(testing|test set|validation set)'
        order by s.ordinal limit 40
    )
    select distinct s.id,s.paper_id,s.page,s.bbox,s.section,s.kind,s.quote,p.provenance,p.private_document_id
    from rpn_cloud.passages s join rpn_cloud.papers p
      on p.workspace_id=s.workspace_id and p.id=s.paper_id
    join anchors a on s.ordinal between a.ordinal-3 and a.ordinal
    where s.workspace_id=corpus_id and s.paper_id=source_id and p.provenance='server_verified'
    order by s.id limit 160;
$$;
revoke all on function public.rpn_cloud_table_context(uuid,text) from public,anon,authenticated,service_role;
grant execute on function public.rpn_cloud_table_context(uuid,text) to authenticated,service_role;

notify pgrst, 'reload schema';
commit;
