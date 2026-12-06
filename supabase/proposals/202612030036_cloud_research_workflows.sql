begin;
create table rpn_cloud.research_workflows (
 workspace_id uuid not null, id uuid not null default gen_random_uuid(),
 definition jsonb not null check(jsonb_typeof(definition)='object' and octet_length(definition::text)<=6000),
 status text not null default 'running' check(status in ('running','awaiting_review','completed','cancelled')),
 revision int not null default 0 check(revision between 0 and 60),
 created_at timestamptz not null default clock_timestamp(), updated_at timestamptz not null default clock_timestamp(),
 primary key(workspace_id,id), foreign key(workspace_id) references rpn_cloud.workspaces(id) on delete cascade
);
create table rpn_cloud.research_workflow_papers (
 workspace_id uuid not null, workflow_id uuid not null, paper_id text not null,
 primary key(workspace_id,workflow_id,paper_id),
 foreign key(workspace_id,workflow_id) references rpn_cloud.research_workflows(workspace_id,id) on delete cascade,
 foreign key(workspace_id,paper_id) references rpn_cloud.papers(workspace_id,id) on delete cascade
);
create table rpn_cloud.research_workflow_steps (
 workspace_id uuid not null, workflow_id uuid not null, stage text not null
  check(stage in ('claim','gap','challenge','synthesis','stress','experiment')),
 artifact_id uuid, source_ids jsonb not null default '[]'::jsonb
  check(jsonb_typeof(source_ids)='array' and jsonb_array_length(source_ids)<=160),
 state text not null default 'ready' check(state in ('ready','awaiting_review','approved','changes_requested','failed')),
 decision text check(decision in ('approve','request_changes')),
 attempts int not null default 0 check(attempts between 0 and 3),
 note text check(char_length(note)<=600), updated_at timestamptz not null default clock_timestamp(),
 primary key(workspace_id,workflow_id,stage),
 foreign key(workspace_id,workflow_id) references rpn_cloud.research_workflows(workspace_id,id) on delete cascade
);
create table rpn_cloud.research_workflow_events (
 workspace_id uuid not null, workflow_id uuid not null, id bigint generated always as identity primary key,
 stage text, event text not null check(event in ('created','checkpoint','approved','changes_requested','failed','cancelled')),
 detail text check(char_length(detail)<=600), created_at timestamptz not null default clock_timestamp(),
 foreign key(workspace_id,workflow_id) references rpn_cloud.research_workflows(workspace_id,id) on delete cascade
);
create index research_workflow_order on rpn_cloud.research_workflows(workspace_id,created_at desc);
create index research_workflow_event_order on rpn_cloud.research_workflow_events(workspace_id,workflow_id,id desc);
alter table rpn_cloud.research_workflows enable row level security;
alter table rpn_cloud.research_workflows force row level security;
alter table rpn_cloud.research_workflow_papers enable row level security;
alter table rpn_cloud.research_workflow_papers force row level security;
alter table rpn_cloud.research_workflow_steps enable row level security;
alter table rpn_cloud.research_workflow_steps force row level security;
alter table rpn_cloud.research_workflow_events enable row level security;
alter table rpn_cloud.research_workflow_events force row level security;
revoke all on rpn_cloud.research_workflows,rpn_cloud.research_workflow_papers,
 rpn_cloud.research_workflow_steps,rpn_cloud.research_workflow_events from public,anon,authenticated,service_role;
grant select,insert,update,delete on rpn_cloud.research_workflows,rpn_cloud.research_workflow_papers,
 rpn_cloud.research_workflow_steps,rpn_cloud.research_workflow_events to service_role;
grant usage on sequence rpn_cloud.research_workflow_events_id_seq to service_role;

create function rpn_cloud.erase_research_workflow_source() returns trigger language plpgsql security invoker
set search_path='' as $$
begin
 delete from rpn_cloud.research_workflows w where w.workspace_id=old.workspace_id and exists (
  select 1 from rpn_cloud.research_workflow_steps s where s.workspace_id=w.workspace_id
   and s.workflow_id=w.id and s.source_ids ? old.id);
 return old;
end;
$$;
create trigger research_workflow_source_erasure before delete on rpn_cloud.passages
for each row execute function rpn_cloud.erase_research_workflow_source();
create function rpn_cloud.erase_research_workflow_artifact() returns trigger language plpgsql security invoker
set search_path='' as $$
declare stage_name text;
begin
 stage_name := case tg_table_name when 'claim_nodes' then 'claim'
  when 'scientific_records' then 'gap' when 'gap_challenge_runs' then 'challenge'
  when 'synthesis_runs' then 'synthesis' when 'stress_runs' then 'stress'
  when 'experiment_plans' then 'experiment' end;
 delete from rpn_cloud.research_workflows w where w.workspace_id=old.workspace_id and exists (
  select 1 from rpn_cloud.research_workflow_steps s where s.workspace_id=w.workspace_id
   and s.workflow_id=w.id and s.stage=stage_name and s.artifact_id=old.id);
 return old;
end;
$$;
create trigger research_workflow_claim_erasure before delete on rpn_cloud.claim_nodes
for each row execute function rpn_cloud.erase_research_workflow_artifact();
create trigger research_workflow_gap_erasure before delete on rpn_cloud.scientific_records
for each row execute function rpn_cloud.erase_research_workflow_artifact();
create trigger research_workflow_challenge_erasure before delete on rpn_cloud.gap_challenge_runs
for each row execute function rpn_cloud.erase_research_workflow_artifact();
create trigger research_workflow_synthesis_erasure before delete on rpn_cloud.synthesis_runs
for each row execute function rpn_cloud.erase_research_workflow_artifact();
create trigger research_workflow_stress_erasure before delete on rpn_cloud.stress_runs
for each row execute function rpn_cloud.erase_research_workflow_artifact();
create trigger research_workflow_plan_erasure before delete on rpn_cloud.experiment_plans
for each row execute function rpn_cloud.erase_research_workflow_artifact();

create function public.rpn_research_workflows(actor_id uuid,actor_session uuid,corpus_id uuid,
 operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare wid uuid; stage_name text; aid uuid; sources jsonb; selected_scope jsonb; current_revision int;
        ready boolean; source_count int;
begin
 if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
    or not exists(select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id)
    then return null; end if;
 if operation='list' then
  return coalesce((select jsonb_agg(jsonb_build_object('id',w.id,'definition',w.definition,
   'status',w.status,'revision',w.revision,'created_at',w.created_at,'updated_at',w.updated_at,
   'completed_steps',(select count(*) from rpn_cloud.research_workflow_steps s where s.workspace_id=corpus_id
      and s.workflow_id=w.id and s.state='approved')) order by w.created_at desc,w.id)
   from rpn_cloud.research_workflows w where w.workspace_id=corpus_id),'[]'::jsonb);
 end if;
 wid := nullif(options->>'workflow_id','')::uuid;
 if operation='get' then
  return (select jsonb_build_object('id',w.id,'definition',w.definition,'status',w.status,
   'revision',w.revision,'created_at',w.created_at,'updated_at',w.updated_at,
   'steps',coalesce((select jsonb_agg(jsonb_build_object('stage',s.stage,'artifact_id',s.artifact_id,
      'source_ids',s.source_ids,'state',s.state,'decision',s.decision,'attempts',s.attempts,
      'note',s.note,'updated_at',s.updated_at) order by array_position(
      array['claim','gap','challenge','synthesis','stress','experiment'],s.stage))
      from rpn_cloud.research_workflow_steps s where s.workspace_id=corpus_id and s.workflow_id=w.id),'[]'::jsonb),
   'events',coalesce((select jsonb_agg(jsonb_build_object('stage',e.stage,'event',e.event,
      'detail',e.detail,'created_at',e.created_at) order by e.id desc)
      from rpn_cloud.research_workflow_events e where e.workspace_id=corpus_id and e.workflow_id=w.id),'[]'::jsonb))
   from rpn_cloud.research_workflows w where w.workspace_id=corpus_id and w.id=wid);
 end if;
 perform pg_advisory_xact_lock(hashtextextended('rpn_workflow:'||corpus_id::text,0));
 if operation='create' then
  selected_scope := options->'definition'->'paper_ids';
  if jsonb_typeof(selected_scope) is distinct from 'array' or jsonb_array_length(selected_scope) not between 1 and 4
   or options->'definition'->>'version' is distinct from 'research-workflow-v1'
   or (select count(*) from rpn_cloud.research_workflows w where w.workspace_id=corpus_id)>=20
   or (select count(distinct value) from jsonb_array_elements_text(selected_scope))<>jsonb_array_length(selected_scope)
   or exists(select 1 from jsonb_array_elements_text(selected_scope) p where not exists(
     select 1 from rpn_cloud.papers d where d.workspace_id=corpus_id and d.id=p.value
      and d.provenance='server_verified')) then return null; end if;
  insert into rpn_cloud.research_workflows(workspace_id,definition)
    values(corpus_id,options->'definition') returning id into wid;
  insert into rpn_cloud.research_workflow_papers(workspace_id,workflow_id,paper_id)
   select corpus_id,wid,value from jsonb_array_elements_text(selected_scope);
  insert into rpn_cloud.research_workflow_steps(workspace_id,workflow_id,stage)
   select corpus_id,wid,unnest(array['claim','gap','challenge','synthesis','stress','experiment']);
  insert into rpn_cloud.research_workflow_events(workspace_id,workflow_id,event)
   values(corpus_id,wid,'created');
  return jsonb_build_object('id',wid);
 end if;
 if wid is null then return null; end if;
 select w.definition->'paper_ids',w.revision into selected_scope,current_revision
  from rpn_cloud.research_workflows w where w.workspace_id=corpus_id and w.id=wid
   and w.status not in ('cancelled','completed')
  for update;
 if current_revision is null or current_revision<>(options->>'expected_revision')::int then return null; end if;
 if operation='cancel' then
  update rpn_cloud.research_workflows set status='cancelled',revision=revision+1,
   updated_at=clock_timestamp() where workspace_id=corpus_id and id=wid;
  insert into rpn_cloud.research_workflow_events(workspace_id,workflow_id,event)
   values(corpus_id,wid,'cancelled');
  return jsonb_build_object('revision',current_revision+1);
 end if;
 stage_name := options->>'stage';
 if stage_name not in ('claim','gap','challenge','synthesis','stress','experiment') then return null; end if;
 if operation='checkpoint' then
  aid := (options->>'artifact_id')::uuid; sources := options->'source_ids';
  if jsonb_typeof(sources) is distinct from 'array' or jsonb_array_length(sources) not between 1 and 160
   or (select count(distinct value) from jsonb_array_elements_text(sources))<>jsonb_array_length(sources)
   or exists(select 1 from jsonb_array_elements_text(sources) c where not exists(
     select 1 from rpn_cloud.passages p where p.workspace_id=corpus_id and p.id=c.value
      and p.kind='text' and selected_scope ? p.paper_id)) then return null; end if;
  if stage_name='claim' then
   ready := exists(select 1 from rpn_cloud.claim_nodes a join rpn_cloud.passages p
      on p.workspace_id=a.workspace_id and p.id=a.citation_id
      where a.workspace_id=corpus_id and a.id=aid and selected_scope ? p.paper_id and sources ? a.citation_id);
  elsif stage_name='gap' then
   ready := exists(select 1 from rpn_cloud.scientific_records a where a.workspace_id=corpus_id and a.id=aid
      and a.kind='gap' and sources ? a.citation_id);
  elsif stage_name='challenge' then
   ready := exists(select 1 from rpn_cloud.gap_challenge_runs a where a.workspace_id=corpus_id and a.id=aid
      and exists(select 1 from rpn_cloud.gap_challenge_candidates c where c.workspace_id=corpus_id
       and c.run_id=aid and sources ? c.citation_id));
  elsif stage_name='synthesis' then
   ready := exists(select 1 from rpn_cloud.synthesis_runs a where a.workspace_id=corpus_id and a.id=aid
      and a.source_ids=sources and a.scope <@ selected_scope);
  elsif stage_name='stress' then
   ready := exists(select 1 from rpn_cloud.stress_runs a where a.workspace_id=corpus_id and a.id=aid
      and a.source_ids=sources and a.scope <@ selected_scope);
  else
   ready := exists(select 1 from rpn_cloud.experiment_plans a where a.workspace_id=corpus_id and a.id=aid
      and a.source_ids=sources and a.scope <@ selected_scope);
  end if;
  if not ready or not exists(select 1 from rpn_cloud.research_workflow_steps s where s.workspace_id=corpus_id
      and s.workflow_id=wid and s.stage=stage_name and s.attempts<3 and s.state<>'approved') then return null; end if;
  if stage_name='gap' and not exists(select 1 from rpn_cloud.scientific_records a
      join rpn_cloud.research_workflow_steps prior on prior.workspace_id=a.workspace_id
       and prior.workflow_id=wid and prior.stage='claim' and prior.artifact_id=a.claim_id
      where a.workspace_id=corpus_id and a.id=aid) then return null; end if;
  if stage_name='challenge' and not exists(select 1 from rpn_cloud.gap_challenge_runs a
      join rpn_cloud.research_workflow_steps prior on prior.workspace_id=a.workspace_id
       and prior.workflow_id=wid and prior.stage='gap' and prior.artifact_id=a.gap_id
      where a.workspace_id=corpus_id and a.id=aid) then return null; end if;
  if stage_name='stress' and not exists(select 1 from rpn_cloud.stress_runs a
      join rpn_cloud.research_workflow_steps prior on prior.workspace_id=a.workspace_id
       and prior.workflow_id=wid and prior.stage='claim' and prior.artifact_id=a.claim_id
      where a.workspace_id=corpus_id and a.id=aid) then return null; end if;
  if stage_name='experiment' and not exists(select 1 from rpn_cloud.experiment_plans a
      join rpn_cloud.research_workflow_steps prior on prior.workspace_id=a.workspace_id
       and prior.workflow_id=wid and prior.stage='gap' and prior.artifact_id=a.gap_id
      where a.workspace_id=corpus_id and a.id=aid) then return null; end if;
  if (stage_name in ('gap','challenge','synthesis','stress','experiment')) and not exists(
   select 1 from rpn_cloud.research_workflow_steps s where s.workspace_id=corpus_id and s.workflow_id=wid
    and s.stage=case stage_name when 'gap' then 'claim' when 'challenge' then 'gap'
      when 'synthesis' then 'challenge' when 'stress' then 'synthesis' else 'stress' end
    and s.state='approved') then return null; end if;
  update rpn_cloud.research_workflow_steps set artifact_id=aid,source_ids=sources,
   state='awaiting_review',decision=null,attempts=attempts+1,updated_at=clock_timestamp()
   where workspace_id=corpus_id and workflow_id=wid and stage=stage_name;
  update rpn_cloud.research_workflows set status='awaiting_review',revision=revision+1,
   updated_at=clock_timestamp() where workspace_id=corpus_id and id=wid;
  insert into rpn_cloud.research_workflow_events(workspace_id,workflow_id,stage,event)
   values(corpus_id,wid,stage_name,'checkpoint');
  return jsonb_build_object('revision',current_revision+1);
 end if;
 if operation='decide' then
  if not exists(select 1 from rpn_cloud.research_workflow_steps s where s.workspace_id=corpus_id
    and s.workflow_id=wid and s.stage=stage_name and s.state='awaiting_review') then return null; end if;
  update rpn_cloud.research_workflow_steps set decision=options->>'decision',
   state=case when options->>'decision'='approve' then 'approved' else 'changes_requested' end,
   note=options->>'note',updated_at=clock_timestamp()
   where workspace_id=corpus_id and workflow_id=wid and stage=stage_name;
  update rpn_cloud.research_workflows set status=case when stage_name='experiment'
    and options->>'decision'='approve' then 'completed' else 'running' end,
    revision=revision+1,updated_at=clock_timestamp() where workspace_id=corpus_id and id=wid;
  insert into rpn_cloud.research_workflow_events(workspace_id,workflow_id,stage,event,detail)
   values(corpus_id,wid,stage_name,case when options->>'decision'='approve' then 'approved'
    else 'changes_requested' end,options->>'note');
  return jsonb_build_object('revision',current_revision+1);
 end if;
 return null;
end;
$$;
revoke all on function public.rpn_research_workflows(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_research_workflows(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
