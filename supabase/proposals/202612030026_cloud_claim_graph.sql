begin;

create table rpn_cloud.claim_nodes (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    citation_id text not null,
    statement text not null check (char_length(statement) between 30 and 700),
    context jsonb not null check (jsonb_typeof(context) = 'object' and octet_length(context::text) <= 8192),
    created_at timestamptz not null default clock_timestamp(),
    primary key (workspace_id,id),
    unique (workspace_id,citation_id,statement),
    foreign key (workspace_id,citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade
);

create table rpn_cloud.claim_reviews (
    workspace_id uuid not null,
    claim_id uuid not null,
    id bigint generated always as identity primary key,
    decision text not null check (decision in ('confirmed','rejected','needs_review')),
    note text not null check (char_length(note) between 1 and 600),
    created_at timestamptz not null default clock_timestamp(),
    foreign key (workspace_id,claim_id) references rpn_cloud.claim_nodes(workspace_id,id) on delete cascade
);
create index cloud_claim_review_order on rpn_cloud.claim_reviews(workspace_id,claim_id,id desc);

create table rpn_cloud.claim_edges (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    source_id uuid not null,
    target_id uuid not null,
    relationship text not null check (relationship in ('supports','contradicts','qualifies','extends','replicates',
        'partially_supports','not_comparable','insufficient_evidence')),
    note text not null check (char_length(note) between 12 and 600),
    created_at timestamptz not null default clock_timestamp(),
    primary key (workspace_id,id),
    unique (workspace_id,source_id,target_id,relationship),
    check (source_id <> target_id),
    foreign key (workspace_id,source_id) references rpn_cloud.claim_nodes(workspace_id,id) on delete cascade,
    foreign key (workspace_id,target_id) references rpn_cloud.claim_nodes(workspace_id,id) on delete cascade
);

alter table rpn_cloud.claim_nodes enable row level security;
alter table rpn_cloud.claim_nodes force row level security;
alter table rpn_cloud.claim_reviews enable row level security;
alter table rpn_cloud.claim_reviews force row level security;
alter table rpn_cloud.claim_edges enable row level security;
alter table rpn_cloud.claim_edges force row level security;
revoke all on rpn_cloud.claim_nodes, rpn_cloud.claim_reviews, rpn_cloud.claim_edges from public, anon, authenticated, service_role;
grant select, insert, delete on rpn_cloud.claim_nodes, rpn_cloud.claim_reviews, rpn_cloud.claim_edges to service_role;
grant usage on sequence rpn_cloud.claim_reviews_id_seq to service_role;

create function public.rpn_cloud_claim_graph(actor_id uuid, actor_session uuid, corpus_id uuid, operation text, options jsonb)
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
            and c.citation_id=options->>'citation_id' and c.statement=options->>'statement';
        if claim is not null then return jsonb_build_object('id',claim,'existing',true); end if;
        if (select count(*) from rpn_cloud.claim_nodes c where c.workspace_id=corpus_id) >= 60 then return null; end if;
        insert into rpn_cloud.claim_nodes(workspace_id,citation_id,statement,context)
        select corpus_id,p.id,options->>'statement',options->'context'
        from rpn_cloud.passages p join rpn_cloud.papers d on d.workspace_id=p.workspace_id and d.id=p.paper_id
        where p.workspace_id=corpus_id and p.id=options->>'citation_id' and d.provenance='server_verified'
            and p.kind='text' and strpos(p.quote,options->>'statement') > 0
            and not exists (select from jsonb_each_text(options->'context') pair
                            where char_length(pair.value) not between 1 and 160 or strpos(p.quote,pair.value)=0)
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
revoke all on function public.rpn_cloud_claim_graph(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_cloud_claim_graph(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst, 'reload schema';
commit;
