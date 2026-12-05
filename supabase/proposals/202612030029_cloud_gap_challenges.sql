begin;

create table rpn_cloud.gap_challenge_runs (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    gap_id uuid not null,
    query text not null check (char_length(query) between 3 and 300),
    status text not null default 'searched_private_corpus',
    created_at timestamptz not null default clock_timestamp(),
    primary key (workspace_id,id),
    foreign key (workspace_id,gap_id) references rpn_cloud.scientific_records(workspace_id,id) on delete cascade
);
create table rpn_cloud.gap_challenge_candidates (
    workspace_id uuid not null,
    id uuid not null default gen_random_uuid(),
    run_id uuid not null,
    citation_id text not null,
    matched_terms jsonb not null check (jsonb_typeof(matched_terms)='array' and jsonb_array_length(matched_terms) between 1 and 10),
    screening_hint text not null default 'requires_full_text_review',
    primary key (workspace_id,id),
    unique (workspace_id,run_id,citation_id),
    foreign key (workspace_id,run_id) references rpn_cloud.gap_challenge_runs(workspace_id,id) on delete cascade,
    foreign key (workspace_id,citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade
);
create table rpn_cloud.gap_screenings (
    workspace_id uuid not null,
    candidate_id uuid not null,
    id bigint generated always as identity primary key,
    verdict text not null check (verdict in ('direct_counterexample','partial_counterexample',
        'related_but_different','insufficient_information','requires_full_text_review','not_relevant')),
    note text not null check (char_length(note) between 1 and 600),
    created_at timestamptz not null default clock_timestamp(),
    foreign key (workspace_id,candidate_id) references rpn_cloud.gap_challenge_candidates(workspace_id,id) on delete cascade
);
create index gap_run_order on rpn_cloud.gap_challenge_runs(workspace_id,gap_id,created_at desc);
create index gap_screen_order on rpn_cloud.gap_screenings(workspace_id,candidate_id,id desc);
alter table rpn_cloud.gap_challenge_runs enable row level security;
alter table rpn_cloud.gap_challenge_runs force row level security;
alter table rpn_cloud.gap_challenge_candidates enable row level security;
alter table rpn_cloud.gap_challenge_candidates force row level security;
alter table rpn_cloud.gap_screenings enable row level security;
alter table rpn_cloud.gap_screenings force row level security;
revoke all on rpn_cloud.gap_challenge_runs,rpn_cloud.gap_challenge_candidates,rpn_cloud.gap_screenings from public,anon,authenticated,service_role;
grant select,insert on rpn_cloud.gap_challenge_runs,rpn_cloud.gap_challenge_candidates,rpn_cloud.gap_screenings to service_role;
grant usage on sequence rpn_cloud.gap_screenings_id_seq to service_role;

create function public.rpn_gap_challenges(actor_id uuid,actor_session uuid,corpus_id uuid,
    operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare gap_uuid uuid; run_uuid uuid; candidate_uuid uuid; choices jsonb; scope_ids jsonb;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if operation='list_challenges' then
        return coalesce((select jsonb_agg(jsonb_build_object(
            'id',r.id,'gap_id',r.gap_id,'query',r.query,'status',r.status,'created_at',r.created_at,
            'candidates',coalesce((select jsonb_agg(jsonb_build_object(
                'id',c.id,'citation_id',c.citation_id,'matched_terms',c.matched_terms,
                'screening_hint',c.screening_hint,
                'source',jsonb_build_object('id',p.id,'paper_id',p.paper_id,'page',p.page,
                    'section',p.section,'quote',p.quote,'bbox',p.bbox),
                'screenings',coalesce((select jsonb_agg(jsonb_build_object('verdict',s.verdict,
                    'note',s.note,'created_at',s.created_at) order by s.id desc)
                    from rpn_cloud.gap_screenings s where s.workspace_id=corpus_id and s.candidate_id=c.id),'[]'::jsonb))
                order by c.id) from rpn_cloud.gap_challenge_candidates c join rpn_cloud.passages p
                on p.workspace_id=c.workspace_id and p.id=c.citation_id
                where c.workspace_id=corpus_id and c.run_id=r.id),'[]'::jsonb))
            order by r.created_at desc,r.id)
            from rpn_cloud.gap_challenge_runs r where r.workspace_id=corpus_id), '[]'::jsonb);
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_gap_challenge:'||corpus_id::text,0));
    if operation='challenge_gap' then
        gap_uuid := (options->>'gap_id')::uuid;
        choices := options->'candidates';
        select g.scope into scope_ids from rpn_cloud.scientific_records g
            where g.workspace_id=corpus_id and g.id=gap_uuid and g.kind='gap';
        if scope_ids is null or jsonb_typeof(choices)<>'array' or jsonb_array_length(choices)>8
            or char_length(options->>'query') not between 3 and 300
            or (select count(*) from rpn_cloud.gap_challenge_runs r where r.workspace_id=corpus_id and r.gap_id=gap_uuid)>=6
            or exists (select 1 from jsonb_array_elements(choices) candidate
                where jsonb_typeof(candidate->'matched_terms')<>'array'
                    or jsonb_array_length(candidate->'matched_terms') not between 1 and 10
                    or not exists (select 1 from rpn_cloud.passages p join rpn_cloud.papers d
                        on d.workspace_id=p.workspace_id and d.id=p.paper_id
                        where p.workspace_id=corpus_id and p.id=candidate->>'citation_id'
                            and d.provenance='server_verified' and p.kind='text'
                            and scope_ids ? p.paper_id
                            and p.paper_id<>(select source_paper.paper_id from rpn_cloud.scientific_records g
                                join rpn_cloud.passages source_paper on source_paper.workspace_id=g.workspace_id
                                    and source_paper.id=g.citation_id
                                where g.workspace_id=corpus_id and g.id=gap_uuid)
                            and p.id<>(select g.citation_id from rpn_cloud.scientific_records g
                                where g.workspace_id=corpus_id and g.id=gap_uuid))) then return null;
        end if;
        insert into rpn_cloud.gap_challenge_runs(workspace_id,gap_id,query)
        values(corpus_id,gap_uuid,options->>'query') returning id into run_uuid;
        insert into rpn_cloud.gap_challenge_candidates(workspace_id,run_id,citation_id,matched_terms)
        select corpus_id,run_uuid,c->>'citation_id',c->'matched_terms'
        from jsonb_array_elements(choices) c;
        return jsonb_build_object('id',run_uuid,'candidate_count',jsonb_array_length(choices));
    end if;
    if operation='screen_gap' then
        candidate_uuid := (options->>'candidate_id')::uuid;
        if (select count(*) from rpn_cloud.gap_screenings s where s.workspace_id=corpus_id and s.candidate_id=candidate_uuid)>=10
            then return null; end if;
        insert into rpn_cloud.gap_screenings(workspace_id,candidate_id,verdict,note)
        select corpus_id,c.id,options->>'verdict',options->>'note'
        from rpn_cloud.gap_challenge_candidates c where c.workspace_id=corpus_id and c.id=candidate_uuid;
        return to_jsonb(found);
    end if;
    return null;
end;
$$;
revoke all on function public.rpn_gap_challenges(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_gap_challenges(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
