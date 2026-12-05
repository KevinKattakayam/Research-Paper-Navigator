begin;

create table rpn_cloud.stress_runs (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    claim_id uuid not null,
    citation_id text not null,
    scope jsonb not null check(jsonb_typeof(scope)='array' and jsonb_array_length(scope) between 1 and 4),
    source_ids jsonb not null check(jsonb_typeof(source_ids)='array' and jsonb_array_length(source_ids) between 1 and 26),
    payload jsonb not null check(jsonb_typeof(payload)='object' and octet_length(payload::text)<=80000),
    created_at timestamptz not null default clock_timestamp(),
    primary key(workspace_id,id),
    foreign key(workspace_id,claim_id) references rpn_cloud.claim_nodes(workspace_id,id) on delete cascade,
    foreign key(workspace_id,citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade
);
create table rpn_cloud.stress_reviews (
    workspace_id uuid not null,
    run_id uuid not null,
    id bigint generated always as identity primary key,
    outcome text not null check(outcome in ('supported_within_reviewed_evidence','partially_supported',
        'requires_qualification','conflicting_evidence_exists','not_scientifically_comparable',
        'insufficient_evidence','requires_further_investigation')),
    note text not null check(char_length(note) between 1 and 800),
    evidence_ids jsonb not null check(jsonb_typeof(evidence_ids)='array' and jsonb_array_length(evidence_ids)<=8),
    created_at timestamptz not null default clock_timestamp(),
    foreign key(workspace_id,run_id) references rpn_cloud.stress_runs(workspace_id,id) on delete cascade
);
create index stress_order on rpn_cloud.stress_runs(workspace_id,created_at desc);
create index stress_review_order on rpn_cloud.stress_reviews(workspace_id,run_id,id desc);
alter table rpn_cloud.stress_runs enable row level security;
alter table rpn_cloud.stress_runs force row level security;
alter table rpn_cloud.stress_reviews enable row level security;
alter table rpn_cloud.stress_reviews force row level security;
revoke all on rpn_cloud.stress_runs,rpn_cloud.stress_reviews from public,anon,authenticated,service_role;
grant select,insert,delete on rpn_cloud.stress_runs,rpn_cloud.stress_reviews to service_role;
grant usage on sequence rpn_cloud.stress_reviews_id_seq to service_role;

create function rpn_cloud.invalidate_stress_source() returns trigger language plpgsql security invoker
set search_path='' as $$
begin
    delete from rpn_cloud.stress_runs r where r.workspace_id=old.workspace_id and r.source_ids ? old.id;
    return old;
end;
$$;
create trigger stress_source_erasure before delete on rpn_cloud.passages
for each row execute function rpn_cloud.invalidate_stress_source();

create function public.rpn_stress_records(actor_id uuid,actor_session uuid,corpus_id uuid,
    operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare run_uuid uuid; scope_ids jsonb; sources jsonb;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists(select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if operation='list_stress' then
        return coalesce((select jsonb_agg(jsonb_build_object('id',r.id,'claim_id',r.claim_id,
            'citation_id',r.citation_id,'scope',r.scope,'source_ids',r.source_ids,
            'conclusion',r.payload->>'conclusion','created_at',r.created_at,
            'reviews',coalesce((select jsonb_agg(jsonb_build_object('outcome',v.outcome,
                'note',v.note,'evidence_ids',v.evidence_ids,'created_at',v.created_at) order by v.id desc)
                from rpn_cloud.stress_reviews v where v.workspace_id=corpus_id and v.run_id=r.id),'[]'::jsonb))
            order by r.created_at desc,r.id) from rpn_cloud.stress_runs r where r.workspace_id=corpus_id),'[]'::jsonb);
    end if;
    if operation='get_stress' then
        run_uuid := (options->>'run_id')::uuid;
        return (select jsonb_build_object('id',r.id,'payload',r.payload,'scope',r.scope,
            'created_at',r.created_at) from rpn_cloud.stress_runs r where r.workspace_id=corpus_id and r.id=run_uuid);
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_stress:'||corpus_id::text,0));
    if operation='save_stress' then
        scope_ids := options->'scope'; sources := options->'source_ids';
        if jsonb_typeof(scope_ids)<>'array' or jsonb_array_length(scope_ids) not between 1 and 4
            or jsonb_typeof(sources)<>'array' or jsonb_array_length(sources) not between 1 and 26
            or jsonb_typeof(options->'payload')<>'object'
            or options->'payload'->'source_ids' is distinct from sources
            or octet_length((options->'payload')::text)>80000
            or (select count(*) from rpn_cloud.stress_runs r where r.workspace_id=corpus_id)>=15
            or (select count(distinct value) from jsonb_array_elements_text(scope_ids))<>jsonb_array_length(scope_ids)
            or (select count(distinct value) from jsonb_array_elements_text(sources))<>jsonb_array_length(sources)
            or not sources ? (options->>'citation_id')
            or exists(select 1 from jsonb_array_elements_text(scope_ids) scope
                where not exists(select 1 from rpn_cloud.papers p where p.workspace_id=corpus_id
                    and p.id=scope.value and p.provenance='server_verified'))
            or exists(select 1 from jsonb_array_elements_text(sources) source
                where not exists(select 1 from rpn_cloud.passages p join rpn_cloud.papers d
                    on d.workspace_id=p.workspace_id and d.id=p.paper_id
                    where p.workspace_id=corpus_id and p.id=source.value and p.kind='text'
                        and d.provenance='server_verified' and scope_ids ? p.paper_id)) then return null;
        end if;
        insert into rpn_cloud.stress_runs(workspace_id,claim_id,citation_id,scope,source_ids,payload)
        select corpus_id,c.id,c.citation_id,scope_ids,sources,options->'payload'
        from rpn_cloud.claim_nodes c join rpn_cloud.passages p on p.workspace_id=c.workspace_id and p.id=c.citation_id
        where c.workspace_id=corpus_id and c.id=(options->>'claim_id')::uuid
            and c.citation_id=options->>'citation_id' and scope_ids ? p.paper_id
            and options->'payload'->>'conclusion'=c.statement
            and not exists(select 1 from rpn_cloud.claim_reviews v where v.workspace_id=corpus_id
                and v.claim_id=c.id and v.decision='rejected')
        returning id into run_uuid;
        if run_uuid is null then return null; end if;
        return jsonb_build_object('id',run_uuid);
    end if;
    if operation='review_stress' then
        run_uuid := (options->>'run_id')::uuid;
        if (select count(*) from rpn_cloud.stress_reviews v where v.workspace_id=corpus_id and v.run_id=run_uuid)>=12
            then return null; end if;
        insert into rpn_cloud.stress_reviews(workspace_id,run_id,outcome,note,evidence_ids)
        select corpus_id,r.id,options->>'outcome',options->>'note',options->'evidence_ids'
        from rpn_cloud.stress_runs r where r.workspace_id=corpus_id and r.id=run_uuid
            and jsonb_typeof(options->'evidence_ids')='array'
            and not exists(select 1 from jsonb_array_elements_text(options->'evidence_ids') e
                where not r.source_ids ? e.value);
        return to_jsonb(found);
    end if;
    if operation='remove_stress' then
        run_uuid := (options->>'run_id')::uuid;
        delete from rpn_cloud.stress_runs r where r.workspace_id=corpus_id and r.id=run_uuid;
        return to_jsonb(found);
    end if;
    return null;
end;
$$;
revoke all on function public.rpn_stress_records(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_stress_records(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
