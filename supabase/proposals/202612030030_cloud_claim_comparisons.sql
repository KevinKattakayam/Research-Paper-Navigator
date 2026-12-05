begin;

create table rpn_cloud.claim_comparison_runs (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    left_id uuid not null,
    right_id uuid not null,
    left_citation_id text not null,
    right_citation_id text not null,
    algorithm text not null check (algorithm='context-v1'),
    result jsonb not null check (jsonb_typeof(result)='object' and octet_length(result::text)<=24000),
    created_at timestamptz not null default clock_timestamp(),
    primary key(workspace_id,id),
    check(left_id<>right_id),
    foreign key(workspace_id,left_id) references rpn_cloud.claim_nodes(workspace_id,id) on delete cascade,
    foreign key(workspace_id,right_id) references rpn_cloud.claim_nodes(workspace_id,id) on delete cascade,
    foreign key(workspace_id,left_citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade,
    foreign key(workspace_id,right_citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade
);
create table rpn_cloud.claim_comparison_reviews (
    workspace_id uuid not null,
    run_id uuid not null,
    id bigint generated always as identity primary key,
    decision text not null check(decision in ('confirmed','corrected','needs_review','rejected')),
    note text not null check(char_length(note) between 1 and 600),
    created_at timestamptz not null default clock_timestamp(),
    foreign key(workspace_id,run_id) references rpn_cloud.claim_comparison_runs(workspace_id,id) on delete cascade
);
create index claim_comparison_order on rpn_cloud.claim_comparison_runs(workspace_id,created_at desc);
create index claim_comparison_review_order on rpn_cloud.claim_comparison_reviews(workspace_id,run_id,id desc);
alter table rpn_cloud.claim_comparison_runs enable row level security;
alter table rpn_cloud.claim_comparison_runs force row level security;
alter table rpn_cloud.claim_comparison_reviews enable row level security;
alter table rpn_cloud.claim_comparison_reviews force row level security;
revoke all on rpn_cloud.claim_comparison_runs,rpn_cloud.claim_comparison_reviews from public,anon,authenticated,service_role;
grant select,insert on rpn_cloud.claim_comparison_runs,rpn_cloud.claim_comparison_reviews to service_role;
grant usage on sequence rpn_cloud.claim_comparison_reviews_id_seq to service_role;

create function public.rpn_claim_comparisons(actor_id uuid,actor_session uuid,corpus_id uuid,
    operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare run_uuid uuid; left_uuid uuid; right_uuid uuid;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists(select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if operation='list_comparisons' then
        return coalesce((select jsonb_agg(jsonb_build_object(
            'id',r.id,'left_id',r.left_id,'right_id',r.right_id,
            'left_citation_id',r.left_citation_id,'right_citation_id',r.right_citation_id,
            'algorithm',r.algorithm,'result',r.result,'created_at',r.created_at,
            'reviews',coalesce((select jsonb_agg(jsonb_build_object('decision',v.decision,
                'note',v.note,'created_at',v.created_at) order by v.id desc)
                from rpn_cloud.claim_comparison_reviews v where v.workspace_id=corpus_id and v.run_id=r.id),'[]'::jsonb))
            order by r.created_at desc,r.id) from rpn_cloud.claim_comparison_runs r
            where r.workspace_id=corpus_id),'[]'::jsonb);
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_claim_comparisons:'||corpus_id::text,0));
    if operation='save_comparison' then
        left_uuid := (options->>'left_id')::uuid;
        right_uuid := (options->>'right_id')::uuid;
        if left_uuid is null or right_uuid is null or left_uuid=right_uuid
            or (select count(*) from rpn_cloud.claim_comparison_runs r where r.workspace_id=corpus_id)>=40
            or options->>'algorithm' is distinct from 'context-v1'
            or jsonb_typeof(options->'result')<>'object'
            or octet_length((options->'result')::text)>24000 then return null; end if;
        insert into rpn_cloud.claim_comparison_runs
            (workspace_id,left_id,right_id,left_citation_id,right_citation_id,algorithm,result)
        select corpus_id,l.id,r.id,l.citation_id,r.citation_id,'context-v1',options->'result'
        from rpn_cloud.claim_nodes l join rpn_cloud.claim_nodes r on r.workspace_id=l.workspace_id
        where l.workspace_id=corpus_id and l.id=left_uuid and r.id=right_uuid
            and l.citation_id=options->>'left_citation_id'
            and r.citation_id=options->>'right_citation_id'
            and not exists(select 1 from rpn_cloud.claim_reviews v where v.workspace_id=corpus_id
                and v.claim_id in (l.id,r.id) and v.decision='rejected')
        returning id into run_uuid;
        if run_uuid is null then return null; end if;
        return jsonb_build_object('id',run_uuid);
    end if;
    if operation='review_comparison' then
        run_uuid := (options->>'run_id')::uuid;
        if (select count(*) from rpn_cloud.claim_comparison_reviews v where v.workspace_id=corpus_id
            and v.run_id=run_uuid)>=10 then return null; end if;
        insert into rpn_cloud.claim_comparison_reviews(workspace_id,run_id,decision,note)
        select corpus_id,r.id,options->>'decision',options->>'note'
        from rpn_cloud.claim_comparison_runs r where r.workspace_id=corpus_id and r.id=run_uuid;
        return to_jsonb(found);
    end if;
    return null;
end;
$$;
revoke all on function public.rpn_claim_comparisons(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_claim_comparisons(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
