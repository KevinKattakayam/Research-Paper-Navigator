begin;

create table rpn_cloud.experiment_plans (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    gap_id uuid,
    previous_id uuid,
    scope jsonb not null check(jsonb_typeof(scope)='array' and jsonb_array_length(scope) between 1 and 4),
    source_ids jsonb not null check(jsonb_typeof(source_ids)='array' and jsonb_array_length(source_ids) between 1 and 8),
    snapshot jsonb not null check(jsonb_typeof(snapshot)='object' and octet_length(snapshot::text)<=45000),
    created_at timestamptz not null default clock_timestamp(),
    primary key(workspace_id,id),
    foreign key(workspace_id,gap_id) references rpn_cloud.scientific_records(workspace_id,id) on delete cascade,
    foreign key(workspace_id,previous_id) references rpn_cloud.experiment_plans(workspace_id,id) on delete cascade
);
create table rpn_cloud.experiment_plan_reviews (
    workspace_id uuid not null,
    plan_id uuid not null,
    id bigint generated always as identity primary key,
    decision text not null check(decision in ('approve_design','changes_requested','reject_design')),
    note text not null check(char_length(note) between 1 and 800),
    created_at timestamptz not null default clock_timestamp(),
    foreign key(workspace_id,plan_id) references rpn_cloud.experiment_plans(workspace_id,id) on delete cascade
);
create index experiment_plan_order on rpn_cloud.experiment_plans(workspace_id,created_at desc);
create index experiment_plan_review_order on rpn_cloud.experiment_plan_reviews(workspace_id,plan_id,id desc);
alter table rpn_cloud.experiment_plans enable row level security;
alter table rpn_cloud.experiment_plans force row level security;
alter table rpn_cloud.experiment_plan_reviews enable row level security;
alter table rpn_cloud.experiment_plan_reviews force row level security;
revoke all on rpn_cloud.experiment_plans,rpn_cloud.experiment_plan_reviews from public,anon,authenticated,service_role;
grant select,insert,delete on rpn_cloud.experiment_plans,rpn_cloud.experiment_plan_reviews to service_role;
grant usage on sequence rpn_cloud.experiment_plan_reviews_id_seq to service_role;

create function rpn_cloud.erase_experiment_source() returns trigger language plpgsql security invoker
set search_path='' as $$
begin
    delete from rpn_cloud.experiment_plans p where p.workspace_id=old.workspace_id and p.source_ids ? old.id;
    return old;
end;
$$;
create trigger experiment_source_erasure before delete on rpn_cloud.passages
for each row execute function rpn_cloud.erase_experiment_source();

create function public.rpn_experiment_plans(actor_id uuid,actor_session uuid,corpus_id uuid,
    operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare plan_uuid uuid; gap_uuid uuid; previous_uuid uuid; scope_ids jsonb; sources jsonb;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists(select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if operation='list_plans' then
        return coalesce((select jsonb_agg(jsonb_build_object('id',p.id,'gap_id',p.gap_id,
            'previous_id',p.previous_id,'scope',p.scope,'question',p.snapshot #>> '{fields,question,text}',
            'source_ids',p.source_ids,'created_at',p.created_at,'stale',
            p.gap_id is not null and (select count(*) from rpn_cloud.scientific_record_reviews v
                where v.workspace_id=corpus_id and v.record_id=p.gap_id) <>
                (p.snapshot #>> '{origin,review_count}')::int,
            'reviews',coalesce((select jsonb_agg(jsonb_build_object('decision',v.decision,
                'note',v.note,'created_at',v.created_at) order by v.id desc)
                from rpn_cloud.experiment_plan_reviews v where v.workspace_id=corpus_id and v.plan_id=p.id),'[]'::jsonb))
            order by p.created_at desc,p.id) from rpn_cloud.experiment_plans p
            where p.workspace_id=corpus_id),'[]'::jsonb);
    end if;
    if operation='get_plan' then
        plan_uuid := (options->>'plan_id')::uuid;
        return (select jsonb_build_object('id',p.id,'snapshot',p.snapshot,'gap_id',p.gap_id,
            'previous_id',p.previous_id,'created_at',p.created_at,'stale',
            p.gap_id is not null and (select count(*) from rpn_cloud.scientific_record_reviews v
                where v.workspace_id=corpus_id and v.record_id=p.gap_id) <>
                (p.snapshot #>> '{origin,review_count}')::int,
            'reviews',coalesce((select jsonb_agg(jsonb_build_object('decision',v.decision,
                'note',v.note,'created_at',v.created_at) order by v.id desc)
                from rpn_cloud.experiment_plan_reviews v where v.workspace_id=corpus_id and v.plan_id=p.id),'[]'::jsonb))
            from rpn_cloud.experiment_plans p where p.workspace_id=corpus_id and p.id=plan_uuid);
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_experiment:'||corpus_id::text,0));
    if operation='save_plan' then
        scope_ids := options->'scope'; sources := options->'source_ids';
        gap_uuid := nullif(options->>'gap_id','')::uuid;
        previous_uuid := nullif(options->>'previous_id','')::uuid;
        if jsonb_typeof(scope_ids)<>'array' or jsonb_array_length(scope_ids) not between 1 and 4
            or jsonb_typeof(sources)<>'array' or jsonb_array_length(sources) not between 1 and 8
            or jsonb_typeof(options->'snapshot')<>'object'
            or options->'snapshot'->'source_ids' is distinct from sources
            or options->'snapshot'->'paper_ids' is distinct from scope_ids
            or jsonb_typeof(options->'snapshot'->'premises')<>'array'
            or jsonb_array_length(options->'snapshot'->'premises')<>jsonb_array_length(sources)
            or octet_length((options->'snapshot')::text)>45000
            or (select count(*) from rpn_cloud.experiment_plans p where p.workspace_id=corpus_id)>=20
            or (select count(distinct value) from jsonb_array_elements_text(scope_ids))<>jsonb_array_length(scope_ids)
            or (select count(distinct value) from jsonb_array_elements_text(sources))<>jsonb_array_length(sources)
            or exists(select 1 from jsonb_array_elements_text(sources) s where not exists(
                select 1 from jsonb_array_elements(options->'snapshot'->'premises') c where c->>'id'=s.value))
            or exists(select 1 from jsonb_array_elements_text(scope_ids) s where not exists(
                select 1 from rpn_cloud.papers p where p.workspace_id=corpus_id and p.id=s.value
                    and p.provenance='server_verified'))
            or exists(select 1 from jsonb_array_elements_text(sources) s where not exists(
                select 1 from rpn_cloud.passages p join rpn_cloud.papers d
                    on d.workspace_id=p.workspace_id and d.id=p.paper_id
                    where p.workspace_id=corpus_id and p.id=s.value and p.kind='text'
                        and d.provenance='server_verified' and scope_ids ? p.paper_id))
            or exists(select 1 from jsonb_array_elements(options->'snapshot'->'premises') c
                where not exists(select 1 from rpn_cloud.passages p
                    where p.workspace_id=corpus_id and p.id=c->>'id'
                        and p.paper_id=c->>'paper_id' and p.page=(c->>'page')::int
                        and left(p.quote,700)=c->>'quote' and sources ? p.id)) then return null;
        end if;
        if gap_uuid is not null and not exists(select 1 from rpn_cloud.scientific_records g
            where g.workspace_id=corpus_id and g.id=gap_uuid and g.kind='gap'
                and g.citation_id=options->'snapshot'->'origin'->>'source_id'
                and sources ? g.citation_id and g.scope=scope_ids
                and (select count(*) from rpn_cloud.scientific_record_reviews v
                    where v.workspace_id=corpus_id and v.record_id=g.id)=
                    (options->'snapshot' #>> '{origin,review_count}')::int
                and (select v.decision from rpn_cloud.scientific_record_reviews v
                    where v.workspace_id=corpus_id and v.record_id=g.id order by v.id desc limit 1)
                    in ('approve_within_scope','narrow_scope')) then return null; end if;
        if previous_uuid is not null and not exists(select 1 from rpn_cloud.experiment_plans p
            where p.workspace_id=corpus_id and p.id=previous_uuid and p.scope=scope_ids
                and p.gap_id is not distinct from gap_uuid) then return null; end if;
        insert into rpn_cloud.experiment_plans(workspace_id,gap_id,previous_id,scope,source_ids,snapshot)
        values(corpus_id,gap_uuid,previous_uuid,scope_ids,sources,options->'snapshot') returning id into plan_uuid;
        return jsonb_build_object('id',plan_uuid);
    end if;
    if operation='review_plan' then
        plan_uuid := (options->>'plan_id')::uuid;
        if (select count(*) from rpn_cloud.experiment_plan_reviews v where v.workspace_id=corpus_id
            and v.plan_id=plan_uuid)>=12 then return null; end if;
        insert into rpn_cloud.experiment_plan_reviews(workspace_id,plan_id,decision,note)
        select corpus_id,p.id,options->>'decision',options->>'note' from rpn_cloud.experiment_plans p
        where p.workspace_id=corpus_id and p.id=plan_uuid
            and (p.gap_id is null or (select count(*) from rpn_cloud.scientific_record_reviews v
                where v.workspace_id=corpus_id and v.record_id=p.gap_id)=
                    (p.snapshot #>> '{origin,review_count}')::int)
            and (options->>'decision'<>'approve_design' or not exists(
                select 1 from jsonb_array_elements(p.snapshot->'checklist') c
                where c->>'state' in ('missing','review_required')));
        return to_jsonb(found);
    end if;
    if operation='remove_plan' then
        plan_uuid := (options->>'plan_id')::uuid;
        delete from rpn_cloud.experiment_plans p where p.workspace_id=corpus_id and p.id=plan_uuid;
        return to_jsonb(found);
    end if;
    return null;
end;
$$;
revoke all on function public.rpn_experiment_plans(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_experiment_plans(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
