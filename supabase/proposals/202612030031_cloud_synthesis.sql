begin;

create table rpn_cloud.synthesis_runs (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    scope jsonb not null check(jsonb_typeof(scope)='array' and jsonb_array_length(scope) between 2 and 4),
    source_ids jsonb not null check(jsonb_typeof(source_ids)='array' and jsonb_array_length(source_ids) between 1 and 160),
    payload jsonb not null check(jsonb_typeof(payload)='object' and octet_length(payload::text)<=120000),
    created_at timestamptz not null default clock_timestamp(),
    primary key(workspace_id,id)
);
create table rpn_cloud.synthesis_reviews (
    workspace_id uuid not null,
    run_id uuid not null,
    id bigint generated always as identity primary key,
    decision text not null check(decision in ('confirmed_within_scope','needs_review','reject')),
    note text not null check(char_length(note) between 1 and 600),
    created_at timestamptz not null default clock_timestamp(),
    foreign key(workspace_id,run_id) references rpn_cloud.synthesis_runs(workspace_id,id) on delete cascade
);
create index synthesis_order on rpn_cloud.synthesis_runs(workspace_id,created_at desc);
create index synthesis_review_order on rpn_cloud.synthesis_reviews(workspace_id,run_id,id desc);
alter table rpn_cloud.synthesis_runs enable row level security;
alter table rpn_cloud.synthesis_runs force row level security;
alter table rpn_cloud.synthesis_reviews enable row level security;
alter table rpn_cloud.synthesis_reviews force row level security;
revoke all on rpn_cloud.synthesis_runs,rpn_cloud.synthesis_reviews from public,anon,authenticated,service_role;
grant select,insert,delete on rpn_cloud.synthesis_runs,rpn_cloud.synthesis_reviews to service_role;
grant usage on sequence rpn_cloud.synthesis_reviews_id_seq to service_role;

create function rpn_cloud.invalidate_synthesis_source() returns trigger language plpgsql security invoker
set search_path='' as $$
begin
    delete from rpn_cloud.synthesis_runs r where r.workspace_id=old.workspace_id and r.source_ids ? old.id;
    return old;
end;
$$;
create trigger synthesis_source_erasure before delete on rpn_cloud.passages
for each row execute function rpn_cloud.invalidate_synthesis_source();

create function public.rpn_synthesis_records(actor_id uuid,actor_session uuid,corpus_id uuid,
    operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare run_uuid uuid; scope_ids jsonb; sources jsonb;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists(select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if operation='list_syntheses' then
        return coalesce((select jsonb_agg(jsonb_build_object('id',r.id,'scope',r.scope,
            'created_at',r.created_at,'papers',r.payload->'papers','source_ids',r.source_ids,
            'dimensions',jsonb_array_length(r.payload->'rows'),
            'reviews',coalesce((select jsonb_agg(jsonb_build_object('decision',v.decision,
                'note',v.note,'created_at',v.created_at) order by v.id desc)
                from rpn_cloud.synthesis_reviews v where v.workspace_id=corpus_id and v.run_id=r.id),'[]'::jsonb))
            order by r.created_at desc,r.id) from rpn_cloud.synthesis_runs r where r.workspace_id=corpus_id),'[]'::jsonb);
    end if;
    if operation='get_synthesis' then
        run_uuid := (options->>'run_id')::uuid;
        return (select jsonb_build_object('id',r.id,'scope',r.scope,'created_at',r.created_at,
            'payload',r.payload) from rpn_cloud.synthesis_runs r where r.workspace_id=corpus_id and r.id=run_uuid);
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_synthesis:'||corpus_id::text,0));
    if operation='save_synthesis' then
        scope_ids := options->'scope'; sources := options->'source_ids';
        if jsonb_typeof(scope_ids)<>'array' or jsonb_array_length(scope_ids) not between 2 and 4
            or jsonb_typeof(sources)<>'array' or jsonb_array_length(sources) not between 1 and 160
            or jsonb_typeof(options->'payload')<>'object'
            or options->'payload'->'scope' is distinct from scope_ids
            or options->'payload'->'source_ids' is distinct from sources
            or octet_length((options->'payload')::text)>120000
            or (select count(*) from rpn_cloud.synthesis_runs r where r.workspace_id=corpus_id)>=10
            or (select count(distinct value) from jsonb_array_elements_text(scope_ids))<>jsonb_array_length(scope_ids)
            or (select count(distinct value) from jsonb_array_elements_text(sources))<>jsonb_array_length(sources)
            or exists(select 1 from jsonb_array_elements_text(scope_ids) scope
                where not exists(select 1 from rpn_cloud.papers p where p.workspace_id=corpus_id
                    and p.id=scope.value and p.provenance='server_verified'))
            or exists(select 1 from jsonb_array_elements_text(sources) source
                where not exists(select 1 from rpn_cloud.passages p join rpn_cloud.papers d
                    on d.workspace_id=p.workspace_id and d.id=p.paper_id
                    where p.workspace_id=corpus_id and p.id=source.value and p.kind='text'
                        and d.provenance='server_verified' and scope_ids ? p.paper_id)) then return null;
        end if;
        insert into rpn_cloud.synthesis_runs(workspace_id,scope,source_ids,payload)
        values(corpus_id,scope_ids,sources,options->'payload') returning id into run_uuid;
        return jsonb_build_object('id',run_uuid);
    end if;
    if operation='review_synthesis' then
        run_uuid := (options->>'run_id')::uuid;
        if (select count(*) from rpn_cloud.synthesis_reviews v where v.workspace_id=corpus_id and v.run_id=run_uuid)>=10
            then return null; end if;
        insert into rpn_cloud.synthesis_reviews(workspace_id,run_id,decision,note)
        select corpus_id,r.id,options->>'decision',options->>'note'
        from rpn_cloud.synthesis_runs r where r.workspace_id=corpus_id and r.id=run_uuid;
        return to_jsonb(found);
    end if;
    if operation='remove_synthesis' then
        run_uuid := (options->>'run_id')::uuid;
        delete from rpn_cloud.synthesis_runs r where r.workspace_id=corpus_id and r.id=run_uuid;
        return to_jsonb(found);
    end if;
    return null;
end;
$$;
revoke all on function public.rpn_synthesis_records(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_synthesis_records(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
