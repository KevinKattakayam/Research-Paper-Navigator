begin;
create table rpn_cloud.scientific_reports (
 workspace_id uuid not null, id uuid not null default gen_random_uuid(),
 family_id uuid not null, revision int not null check(revision between 1 and 20),
 previous_id uuid, paper_ids jsonb not null check(jsonb_typeof(paper_ids)='array' and jsonb_array_length(paper_ids) between 1 and 5),
 inputs jsonb not null check(jsonb_typeof(inputs)='array' and jsonb_array_length(inputs) between 1 and 12),
 source_ids jsonb not null check(jsonb_typeof(source_ids)='array' and jsonb_array_length(source_ids) between 1 and 24),
 snapshot jsonb not null check(jsonb_typeof(snapshot)='object' and octet_length(snapshot::text)<=240000),
 created_at timestamptz not null default clock_timestamp(),
 primary key(workspace_id,id), unique(workspace_id,family_id,revision),
 foreign key(workspace_id) references rpn_cloud.workspaces(id) on delete cascade,
 foreign key(workspace_id,previous_id) references rpn_cloud.scientific_reports(workspace_id,id) on delete set null (previous_id)
);
create table rpn_cloud.scientific_report_reviews (
 workspace_id uuid not null, report_id uuid not null, id bigint generated always as identity primary key,
 decision text not null check(decision in ('reviewed','request_revision')),
 note text not null check(char_length(note) between 1 and 800),
 created_at timestamptz not null default clock_timestamp(),
 foreign key(workspace_id,report_id) references rpn_cloud.scientific_reports(workspace_id,id) on delete cascade
);
create index scientific_reports_order on rpn_cloud.scientific_reports(workspace_id,created_at desc);
create index scientific_report_review_order on rpn_cloud.scientific_report_reviews(workspace_id,report_id,id desc);
alter table rpn_cloud.scientific_reports enable row level security;
alter table rpn_cloud.scientific_reports force row level security;
alter table rpn_cloud.scientific_report_reviews enable row level security;
alter table rpn_cloud.scientific_report_reviews force row level security;
revoke all on rpn_cloud.scientific_reports,rpn_cloud.scientific_report_reviews from public,anon,authenticated,service_role;
grant select,insert,delete on rpn_cloud.scientific_reports,rpn_cloud.scientific_report_reviews to service_role;
grant usage on sequence rpn_cloud.scientific_report_reviews_id_seq to service_role;
create function rpn_cloud.erase_scientific_report_source() returns trigger language plpgsql security invoker
set search_path='' as $$
begin
 delete from rpn_cloud.scientific_reports r where r.workspace_id=old.workspace_id and r.source_ids ? old.id;
 return old;
end;
$$;
create trigger scientific_report_source_erasure before delete on rpn_cloud.passages
for each row execute function rpn_cloud.erase_scientific_report_source();
create function rpn_cloud.erase_scientific_report_artifact() returns trigger language plpgsql security invoker
set search_path='' as $$
declare artifact_kind text;
begin
 artifact_kind := case tg_table_name when 'claim_nodes' then 'claim'
  when 'claim_comparison_runs' then 'comparison' when 'scientific_records' then 'gap'
  when 'gap_challenge_runs' then 'challenge' when 'synthesis_runs' then 'synthesis'
  when 'stress_runs' then 'stress' when 'experiment_plans' then 'experiment'
  when 'literature_syntheses' then 'literature' when 'research_workflows' then 'workflow' end;
 delete from rpn_cloud.scientific_reports r where r.workspace_id=old.workspace_id
  and r.inputs @> jsonb_build_array(jsonb_build_object('kind',artifact_kind,'id',old.id));
 return old;
end;
$$;
create trigger scientific_report_claim_erasure before delete on rpn_cloud.claim_nodes
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_comparison_erasure before delete on rpn_cloud.claim_comparison_runs
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_gap_erasure before delete on rpn_cloud.scientific_records
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_challenge_erasure before delete on rpn_cloud.gap_challenge_runs
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_synthesis_erasure before delete on rpn_cloud.synthesis_runs
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_stress_erasure before delete on rpn_cloud.stress_runs
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_plan_erasure before delete on rpn_cloud.experiment_plans
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_literature_erasure before delete on rpn_cloud.literature_syntheses
for each row execute function rpn_cloud.erase_scientific_report_artifact();
create trigger scientific_report_workflow_erasure before delete on rpn_cloud.research_workflows
for each row execute function rpn_cloud.erase_scientific_report_artifact();

create function public.rpn_scientific_reports(actor_id uuid,actor_session uuid,corpus_id uuid,
 operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare rid uuid; prior uuid; family uuid; revision_no int; papers jsonb; inputs jsonb;
        sources jsonb; entry jsonb; kind text; identity uuid; valid boolean;
begin
 if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
  or not exists(select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id)
  then return null; end if;
 if operation='list' then
  return coalesce((select jsonb_agg(jsonb_build_object('id',r.id,'title',r.snapshot->>'title',
   'revision',r.revision,'family_id',r.family_id,'paper_count',jsonb_array_length(r.paper_ids),
   'source_count',jsonb_array_length(r.source_ids),'created_at',r.created_at)
   order by r.created_at desc,r.id) from rpn_cloud.scientific_reports r where r.workspace_id=corpus_id),'[]'::jsonb);
 end if;
 rid := nullif(options->>'report_id','')::uuid;
 if operation='get' then
  return (select jsonb_build_object('id',r.id,'family_id',r.family_id,'revision',r.revision,
   'previous_id',r.previous_id,'paper_ids',r.paper_ids,'inputs',r.inputs,'snapshot',r.snapshot,
   'created_at',r.created_at,'reviews',coalesce((select jsonb_agg(jsonb_build_object(
    'decision',v.decision,'note',v.note,'created_at',v.created_at) order by v.id desc)
    from rpn_cloud.scientific_report_reviews v where v.workspace_id=corpus_id and v.report_id=r.id),'[]'::jsonb))
   from rpn_cloud.scientific_reports r where r.workspace_id=corpus_id and r.id=rid);
 end if;
 perform pg_advisory_xact_lock(hashtextextended('rpn_report:'||corpus_id::text,0));
 if operation='save' then
  papers := options->'paper_ids'; inputs := options->'inputs'; sources := options->'source_ids';
  if jsonb_typeof(papers) is distinct from 'array' or jsonb_array_length(papers) not between 1 and 5
   or jsonb_typeof(inputs) is distinct from 'array' or jsonb_array_length(inputs) not between 1 and 12
   or jsonb_typeof(sources) is distinct from 'array' or jsonb_array_length(sources) not between 1 and 24
   or (select count(*) from rpn_cloud.scientific_reports r where r.workspace_id=corpus_id)>=20
   or options->'snapshot'->>'version' is distinct from 'scientific-report-v1'
   or options->'snapshot'->'paper_ids' is distinct from papers
   or options->'snapshot'->'source_ids' is distinct from sources
   or jsonb_typeof(options->'snapshot'->'citations') is distinct from 'array'
   or jsonb_array_length(options->'snapshot'->'citations')<>jsonb_array_length(sources)
   or exists(select 1 from jsonb_array_elements(options->'snapshot'->'citations') c where
      not (sources ? (c->>'id')) or not exists(select 1 from rpn_cloud.passages p
       where p.workspace_id=corpus_id and p.id=c->>'id' and p.paper_id=c->>'paper_id'
        and p.page=(c->>'page')::int and left(p.quote,700)=c->>'quote'))
   or (select count(distinct value) from jsonb_array_elements_text(papers))<>jsonb_array_length(papers)
   or (select count(distinct value) from jsonb_array_elements_text(sources))<>jsonb_array_length(sources)
   or exists(select 1 from jsonb_array_elements_text(papers) p where not exists(
      select 1 from rpn_cloud.papers d where d.workspace_id=corpus_id and d.id=p.value
       and d.provenance='server_verified'))
   or exists(select 1 from jsonb_array_elements_text(sources) c where not exists(
      select 1 from rpn_cloud.passages p where p.workspace_id=corpus_id and p.id=c.value
       and p.kind='text' and papers ? p.paper_id)) then return null; end if;
  for entry in select value from jsonb_array_elements(inputs) loop
   kind := entry->>'kind'; identity := (entry->>'id')::uuid;
   valid := case kind
    when 'claim' then exists(select 1 from rpn_cloud.claim_nodes a where a.workspace_id=corpus_id and a.id=identity)
    when 'comparison' then exists(select 1 from rpn_cloud.claim_comparison_runs a where a.workspace_id=corpus_id and a.id=identity)
    when 'gap' then exists(select 1 from rpn_cloud.scientific_records a where a.workspace_id=corpus_id and a.id=identity and a.kind='gap')
    when 'challenge' then exists(select 1 from rpn_cloud.gap_challenge_runs a where a.workspace_id=corpus_id and a.id=identity)
    when 'synthesis' then exists(select 1 from rpn_cloud.synthesis_runs a where a.workspace_id=corpus_id and a.id=identity)
    when 'stress' then exists(select 1 from rpn_cloud.stress_runs a where a.workspace_id=corpus_id and a.id=identity)
    when 'experiment' then exists(select 1 from rpn_cloud.experiment_plans a where a.workspace_id=corpus_id and a.id=identity)
    when 'literature' then exists(select 1 from rpn_cloud.literature_syntheses a where a.workspace_id=corpus_id and a.id=identity)
    when 'workflow' then exists(select 1 from rpn_cloud.research_workflows a where a.workspace_id=corpus_id and a.id=identity and a.status='completed')
    else false end;
   if not valid then return null; end if;
  end loop;
  prior := nullif(options->>'previous_id','')::uuid;
  if prior is null then
   family := gen_random_uuid(); revision_no := 1;
  else
   select r.family_id,r.revision+1 into family,revision_no from rpn_cloud.scientific_reports r
    where r.workspace_id=corpus_id and r.id=prior and r.paper_ids=papers;
   if family is null or revision_no>20 or exists(select 1 from rpn_cloud.scientific_reports r
      where r.workspace_id=corpus_id and r.family_id=family and r.revision=revision_no) then return null; end if;
  end if;
  insert into rpn_cloud.scientific_reports(workspace_id,family_id,revision,previous_id,paper_ids,
    inputs,source_ids,snapshot) values(corpus_id,family,revision_no,prior,papers,inputs,sources,options->'snapshot')
    returning id into rid;
  return jsonb_build_object('id',rid,'revision',revision_no,'family_id',family);
 end if;
 if rid is null then return null; end if;
 if operation='review' then
  if not exists(select 1 from rpn_cloud.scientific_reports r where r.workspace_id=corpus_id and r.id=rid)
   or (select count(*) from rpn_cloud.scientific_report_reviews v where v.workspace_id=corpus_id and v.report_id=rid)>=12
   then return null; end if;
  insert into rpn_cloud.scientific_report_reviews(workspace_id,report_id,decision,note)
   values(corpus_id,rid,options->>'decision',options->>'note');
  return 'true'::jsonb;
 end if;
 if operation='remove' then
  delete from rpn_cloud.scientific_reports r where r.workspace_id=corpus_id and r.id=rid;
  return to_jsonb(found);
 end if;
 return null;
end;
$$;
revoke all on function public.rpn_scientific_reports(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_scientific_reports(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
