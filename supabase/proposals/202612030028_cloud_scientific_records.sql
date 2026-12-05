begin;

create table rpn_cloud.scientific_records (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    kind text not null check (kind in ('gap','synthesis','stress','experiment','literature','workflow')),
    claim_id uuid,
    citation_id text not null,
    scope jsonb not null check (jsonb_typeof(scope)='array' and jsonb_array_length(scope) between 1 and 4),
    payload jsonb not null check (jsonb_typeof(payload)='object' and octet_length(payload::text) <= 8192),
    created_at timestamptz not null default clock_timestamp(),
    primary key (workspace_id,id),
    unique (workspace_id,kind,claim_id,scope),
    foreign key (workspace_id,claim_id) references rpn_cloud.claim_nodes(workspace_id,id) on delete cascade,
    foreign key (workspace_id,citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade
);
create table rpn_cloud.scientific_record_reviews (
    workspace_id uuid not null,
    record_id uuid not null,
    id bigint generated always as identity primary key,
    decision text not null check (decision in ('approve_within_scope','reject','narrow_scope','needs_review')),
    note text not null check (char_length(note) between 1 and 600),
    created_at timestamptz not null default clock_timestamp(),
    foreign key (workspace_id,record_id) references rpn_cloud.scientific_records(workspace_id,id) on delete cascade
);
create index scientific_review_order on rpn_cloud.scientific_record_reviews(workspace_id,record_id,id desc);
alter table rpn_cloud.scientific_records enable row level security;
alter table rpn_cloud.scientific_records force row level security;
alter table rpn_cloud.scientific_record_reviews enable row level security;
alter table rpn_cloud.scientific_record_reviews force row level security;
revoke all on rpn_cloud.scientific_records,rpn_cloud.scientific_record_reviews from public,anon,authenticated,service_role;
grant select,insert,delete on rpn_cloud.scientific_records,rpn_cloud.scientific_record_reviews to service_role;
grant usage on sequence rpn_cloud.scientific_record_reviews_id_seq to service_role;

create function public.rpn_scientific_records(actor_id uuid, actor_session uuid, corpus_id uuid,
    operation text, options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare rec uuid; scope_ids jsonb; claim_uuid uuid;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if operation='list_gaps' then
        return coalesce((select jsonb_agg(jsonb_build_object(
            'id',r.id,'kind',r.kind,'claim_id',r.claim_id,'citation_id',r.citation_id,
            'scope',r.scope,'proposal',r.payload,'created_at',r.created_at,
            'source',jsonb_build_object('id',p.id,'paper_id',p.paper_id,'page',p.page,
                'section',p.section,'quote',p.quote,'bbox',p.bbox),
            'reviews',coalesce((select jsonb_agg(jsonb_build_object('decision',v.decision,'note',v.note,
                'created_at',v.created_at) order by v.id desc)
                from rpn_cloud.scientific_record_reviews v where v.workspace_id=corpus_id and v.record_id=r.id),'[]'::jsonb))
            order by r.created_at desc,r.id)
            from rpn_cloud.scientific_records r join rpn_cloud.passages p
                on p.workspace_id=r.workspace_id and p.id=r.citation_id
            where r.workspace_id=corpus_id and r.kind='gap'), '[]'::jsonb);
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_scientific:'||corpus_id::text,0));
    if operation='save_gap' then
        scope_ids := options->'scope';
        claim_uuid := (options->>'claim_id')::uuid;
        if jsonb_typeof(scope_ids) <> 'array' or jsonb_array_length(scope_ids) not between 1 and 4
            or exists (select 1 from jsonb_array_elements_text(scope_ids) s
                where not exists (select 1 from rpn_cloud.papers d where d.workspace_id=corpus_id
                    and d.id=s.value and d.provenance='server_verified')) then return null; end if;
        if (select count(*) from rpn_cloud.scientific_records r where r.workspace_id=corpus_id and r.kind='gap') >= 40
            then return null; end if;
        select r.id into rec from rpn_cloud.scientific_records r where r.workspace_id=corpus_id
            and r.kind='gap' and r.claim_id=claim_uuid and r.scope=scope_ids;
        if rec is not null then return jsonb_build_object('id',rec,'existing',true); end if;
        insert into rpn_cloud.scientific_records(workspace_id,kind,claim_id,citation_id,scope,payload)
        select corpus_id,'gap',c.id,p.id,scope_ids,options->'proposal'
        from rpn_cloud.claim_nodes c join rpn_cloud.passages p
            on p.workspace_id=c.workspace_id and p.id=c.citation_id
        where c.workspace_id=corpus_id and c.id=claim_uuid and p.id=options->>'citation_id'
            and scope_ids ? p.paper_id and p.kind='text'
            and options->'proposal'->>'source_quotation'=p.quote
            and options->'proposal'->>'basis' in ('limitation','future_work')
            and strpos(p.quote,options->'proposal'->>'reported_wording') > 0
            and not exists (select 1 from rpn_cloud.claim_reviews v where v.workspace_id=corpus_id
                and v.claim_id=c.id and v.decision='rejected')
        returning id into rec;
        if rec is null then return null; end if;
        return jsonb_build_object('id',rec,'existing',false);
    end if;
    if operation='review_gap' then
        rec := (options->>'record_id')::uuid;
        if (select count(*) from rpn_cloud.scientific_record_reviews v where v.workspace_id=corpus_id
            and v.record_id=rec) >= 12 then return null; end if;
        insert into rpn_cloud.scientific_record_reviews(workspace_id,record_id,decision,note)
        select corpus_id,r.id,options->>'decision',options->>'note'
        from rpn_cloud.scientific_records r where r.workspace_id=corpus_id and r.id=rec and r.kind='gap';
        return to_jsonb(found);
    end if;
    if operation='remove_gap' then
        rec := (options->>'record_id')::uuid;
        delete from rpn_cloud.scientific_records r where r.workspace_id=corpus_id and r.id=rec and r.kind='gap';
        return to_jsonb(found);
    end if;
    return null;
end;
$$;
revoke all on function public.rpn_scientific_records(uuid,uuid,uuid,text,jsonb)
    from public,anon,authenticated,service_role;
grant execute on function public.rpn_scientific_records(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
