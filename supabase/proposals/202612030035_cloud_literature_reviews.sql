begin;
create table rpn_cloud.literature_reviews (
 workspace_id uuid not null, id uuid not null default gen_random_uuid(),
 current_revision int not null default 1 check(current_revision between 1 and 20),
 created_at timestamptz not null default clock_timestamp(), primary key(workspace_id,id)
);
create table rpn_cloud.literature_protocol_versions (
 workspace_id uuid not null, review_id uuid not null, revision int not null check(revision between 1 and 20),
 protocol jsonb not null check(jsonb_typeof(protocol)='object' and octet_length(protocol::text)<=12000),
 created_at timestamptz not null default clock_timestamp(), primary key(workspace_id,review_id,revision),
 foreign key(workspace_id,review_id) references rpn_cloud.literature_reviews(workspace_id,id) on delete cascade
);
create table rpn_cloud.literature_review_papers (
 workspace_id uuid not null, review_id uuid not null, paper_id text not null,
 suspected_duplicate_of text, primary key(workspace_id,review_id,paper_id),
 foreign key(workspace_id,review_id) references rpn_cloud.literature_reviews(workspace_id,id) on delete cascade,
 foreign key(workspace_id,paper_id) references rpn_cloud.papers(workspace_id,id) on delete cascade,
 foreign key(workspace_id,suspected_duplicate_of) references rpn_cloud.papers(workspace_id,id) on delete set null (suspected_duplicate_of)
);
create table rpn_cloud.literature_screenings (
 workspace_id uuid not null, review_id uuid not null, paper_id text not null,
 id bigint generated always as identity primary key,
 stage text not null check(stage in ('title','abstract','full_text')),
 decision text not null check(decision in ('included','excluded','duplicate','requires_full_text','unresolved')),
 reason text not null check(char_length(reason) between 1 and 1200),
 citation_id text, duplicate_of text,
 created_at timestamptz not null default clock_timestamp(),
 foreign key(workspace_id,review_id,paper_id) references rpn_cloud.literature_review_papers(workspace_id,review_id,paper_id) on delete cascade,
 foreign key(workspace_id,citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade,
 foreign key(workspace_id,review_id,duplicate_of) references rpn_cloud.literature_review_papers(workspace_id,review_id,paper_id) on delete set null (duplicate_of)
);
create table rpn_cloud.literature_extractions (
 workspace_id uuid not null, review_id uuid not null, paper_id text not null,
 id bigint generated always as identity primary key,
 field text not null check(char_length(field) between 1 and 160),
 state text not null check(state in ('reported','unavailable')),
 citation_id text, quote text,
 quality text not null check(quality in ('low','moderate','high','unclear')),
 quality_note text not null check(char_length(quality_note)<=600),
 created_at timestamptz not null default clock_timestamp(),
 foreign key(workspace_id,review_id,paper_id) references rpn_cloud.literature_review_papers(workspace_id,review_id,paper_id) on delete cascade,
 foreign key(workspace_id,citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade,
 check((state='reported' and citation_id is not null and char_length(quote) between 1 and 1200)
    or (state='unavailable' and citation_id is null and quote is null))
);
create table rpn_cloud.literature_syntheses (
 workspace_id uuid not null, review_id uuid not null, id uuid not null default gen_random_uuid(),
 snapshot jsonb not null check(jsonb_typeof(snapshot)='object' and octet_length(snapshot::text)<=50000),
 source_ids jsonb not null check(jsonb_typeof(source_ids)='array' and jsonb_array_length(source_ids) between 1 and 24),
 created_at timestamptz not null default clock_timestamp(), primary key(workspace_id,id),
 foreign key(workspace_id,review_id) references rpn_cloud.literature_reviews(workspace_id,id) on delete cascade
);
create index literature_review_order on rpn_cloud.literature_reviews(workspace_id,created_at desc);
create index literature_screen_order on rpn_cloud.literature_screenings(workspace_id,review_id,paper_id,id desc);
create index literature_extraction_order on rpn_cloud.literature_extractions(workspace_id,review_id,paper_id,id desc);
create index literature_synthesis_order on rpn_cloud.literature_syntheses(workspace_id,review_id,created_at desc);
alter table rpn_cloud.literature_reviews enable row level security;
alter table rpn_cloud.literature_reviews force row level security;
alter table rpn_cloud.literature_protocol_versions enable row level security;
alter table rpn_cloud.literature_protocol_versions force row level security;
alter table rpn_cloud.literature_review_papers enable row level security;
alter table rpn_cloud.literature_review_papers force row level security;
alter table rpn_cloud.literature_screenings enable row level security;
alter table rpn_cloud.literature_screenings force row level security;
alter table rpn_cloud.literature_extractions enable row level security;
alter table rpn_cloud.literature_extractions force row level security;
alter table rpn_cloud.literature_syntheses enable row level security;
alter table rpn_cloud.literature_syntheses force row level security;
revoke all on rpn_cloud.literature_reviews,rpn_cloud.literature_protocol_versions,
 rpn_cloud.literature_review_papers,rpn_cloud.literature_screenings,rpn_cloud.literature_extractions,
 rpn_cloud.literature_syntheses from public,anon,authenticated,service_role;
grant select,insert,update,delete on rpn_cloud.literature_reviews,rpn_cloud.literature_protocol_versions,
 rpn_cloud.literature_review_papers,rpn_cloud.literature_screenings,rpn_cloud.literature_extractions,
 rpn_cloud.literature_syntheses to service_role;
grant usage on sequence rpn_cloud.literature_screenings_id_seq,rpn_cloud.literature_extractions_id_seq to service_role;
create function rpn_cloud.erase_literature_source() returns trigger language plpgsql security invoker
set search_path='' as $$
begin
 delete from rpn_cloud.literature_syntheses s where s.workspace_id=old.workspace_id and s.source_ids ? old.id;
 return old;
end;
$$;
create trigger literature_source_erasure before delete on rpn_cloud.passages
for each row execute function rpn_cloud.erase_literature_source();

create function public.rpn_literature_records(actor_id uuid,actor_session uuid,corpus_id uuid,
 operation text,options jsonb) returns jsonb language plpgsql security invoker set search_path='' as $$
declare rec uuid; revision_no int; selected jsonb; candidate text; source_id text;
begin
 if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
    or not exists(select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then return null; end if;
 if operation='list_reviews' then
  return coalesce((select jsonb_agg(jsonb_build_object('id',r.id,'revision',r.current_revision,
    'title',v.protocol->>'title','created_at',r.created_at,
    'paper_count',(select count(*) from rpn_cloud.literature_review_papers p where p.workspace_id=corpus_id and p.review_id=r.id))
    order by r.created_at desc,r.id) from rpn_cloud.literature_reviews r
    join rpn_cloud.literature_protocol_versions v on v.workspace_id=r.workspace_id and v.review_id=r.id
       and v.revision=r.current_revision where r.workspace_id=corpus_id),'[]'::jsonb);
 end if;
 if operation='get_review' then
  rec := (options->>'review_id')::uuid;
  return (select jsonb_build_object('id',r.id,'revision',r.current_revision,'protocol',v.protocol,
    'created_at',r.created_at,
    'papers',coalesce((select jsonb_agg(jsonb_build_object('id',p.paper_id,'title',d.title,'authors',d.authors,
      'doi',d.doi,'filename',d.filename,'suspected_duplicate_of',p.suspected_duplicate_of)
      order by p.paper_id) from rpn_cloud.literature_review_papers p join rpn_cloud.papers d
      on d.workspace_id=p.workspace_id and d.id=p.paper_id
      where p.workspace_id=corpus_id and p.review_id=r.id),'[]'::jsonb),
    'screenings',coalesce((select jsonb_agg(jsonb_build_object('paper_id',s.paper_id,'stage',s.stage,
      'decision',s.decision,'reason',s.reason,'citation_id',s.citation_id,
      'duplicate_of',s.duplicate_of,'created_at',s.created_at) order by s.id desc)
      from rpn_cloud.literature_screenings s where s.workspace_id=corpus_id and s.review_id=r.id),'[]'::jsonb),
    'extractions',coalesce((select jsonb_agg(jsonb_build_object('paper_id',e.paper_id,'field',e.field,
      'state',e.state,'citation_id',e.citation_id,'quote',e.quote,'quality',e.quality,
      'quality_note',e.quality_note,'created_at',e.created_at) order by e.id desc)
      from rpn_cloud.literature_extractions e where e.workspace_id=corpus_id and e.review_id=r.id),'[]'::jsonb),
    'syntheses',coalesce((select jsonb_agg(jsonb_build_object('id',s.id,'snapshot',s.snapshot,
      'created_at',s.created_at) order by s.created_at desc,s.id)
      from rpn_cloud.literature_syntheses s where s.workspace_id=corpus_id and s.review_id=r.id),'[]'::jsonb))
   from rpn_cloud.literature_reviews r join rpn_cloud.literature_protocol_versions v
     on v.workspace_id=r.workspace_id and v.review_id=r.id and v.revision=r.current_revision
   where r.workspace_id=corpus_id and r.id=rec);
 end if;
 perform pg_advisory_xact_lock(hashtextextended('rpn_literature:'||corpus_id::text,0));
 if operation='create_review' then
  selected := options->'paper_ids';
  if jsonb_typeof(selected)<>'array' or jsonb_array_length(selected) not between 1 and 20
     or jsonb_typeof(options->'protocol')<>'object' or octet_length((options->'protocol')::text)>12000
     or (select count(*) from rpn_cloud.literature_reviews r where r.workspace_id=corpus_id)>=10
     or (select count(distinct value) from jsonb_array_elements_text(selected))<>jsonb_array_length(selected)
     or exists(select 1 from jsonb_array_elements_text(selected) p where not exists(
       select 1 from rpn_cloud.papers d where d.workspace_id=corpus_id and d.id=p.value
         and d.provenance='server_verified'))
     or exists(select 1 from jsonb_each_text(coalesce(options->'duplicates','{}'::jsonb)) d
       where d.key not in (select value from jsonb_array_elements_text(selected))
          or d.value not in (select value from jsonb_array_elements_text(selected))
          or d.key=d.value) then return null; end if;
  insert into rpn_cloud.literature_reviews(workspace_id) values(corpus_id) returning id into rec;
  insert into rpn_cloud.literature_protocol_versions(workspace_id,review_id,revision,protocol)
    values(corpus_id,rec,1,options->'protocol');
  insert into rpn_cloud.literature_review_papers(workspace_id,review_id,paper_id,suspected_duplicate_of)
    select corpus_id,rec,p.value,options->'duplicates'->>p.value
    from jsonb_array_elements_text(selected) p;
  return jsonb_build_object('id',rec);
 end if;
 rec := (options->>'review_id')::uuid;
 if operation='revise_review' then
  update rpn_cloud.literature_reviews r set current_revision=r.current_revision+1
    where r.workspace_id=corpus_id and r.id=rec and r.current_revision=(options->>'expected_revision')::int
      and r.current_revision<20 returning current_revision into revision_no;
  if revision_no is null then return null; end if;
  insert into rpn_cloud.literature_protocol_versions(workspace_id,review_id,revision,protocol)
    values(corpus_id,rec,revision_no,options->'protocol');
  delete from rpn_cloud.literature_syntheses s where s.workspace_id=corpus_id and s.review_id=rec;
  return jsonb_build_object('revision',revision_no);
 end if;
 if operation='screen_paper' then
  candidate := options->>'paper_id'; source_id := options->>'citation_id';
  if (select count(*) from rpn_cloud.literature_screenings s where s.workspace_id=corpus_id and s.review_id=rec)>=120
      or not exists(select 1 from rpn_cloud.literature_review_papers p
        where p.workspace_id=corpus_id and p.review_id=rec and p.paper_id=candidate)
      or (source_id is not null and not exists(select 1 from rpn_cloud.passages p join rpn_cloud.papers d
        on d.workspace_id=p.workspace_id and d.id=p.paper_id
        where p.workspace_id=corpus_id and p.id=source_id and p.paper_id=candidate
          and p.kind='text' and d.provenance='server_verified'))
      or (options->>'decision'='included' and options->>'stage'='full_text' and source_id is null)
      or (options->>'decision'='duplicate' and (options->>'duplicate_of' is null
          or not exists(select 1 from rpn_cloud.literature_review_papers p where p.workspace_id=corpus_id
            and p.review_id=rec and p.paper_id=options->>'duplicate_of')))
      or (options->>'decision'<>'duplicate' and options->>'duplicate_of' is not null)
      then return null; end if;
  insert into rpn_cloud.literature_screenings(workspace_id,review_id,paper_id,stage,decision,reason,citation_id,duplicate_of)
    values(corpus_id,rec,candidate,options->>'stage',options->>'decision',options->>'reason',
      source_id,options->>'duplicate_of');
  delete from rpn_cloud.literature_syntheses s where s.workspace_id=corpus_id and s.review_id=rec;
  return 'true'::jsonb;
 end if;
 if operation='extract_paper' then
  candidate := options->>'paper_id'; source_id := options->>'citation_id';
  if (select count(*) from rpn_cloud.literature_extractions e where e.workspace_id=corpus_id and e.review_id=rec)>=120
      or not exists(select 1 from rpn_cloud.literature_review_papers p where p.workspace_id=corpus_id
         and p.review_id=rec and p.paper_id=candidate)
      or not exists(select 1 from rpn_cloud.literature_protocol_versions v
         join rpn_cloud.literature_reviews r on r.workspace_id=v.workspace_id and r.id=v.review_id
         where v.workspace_id=corpus_id and v.review_id=rec and v.revision=r.current_revision
           and v.protocol->'extraction_fields' ? (options->>'field'))
      or (options->>'state'='reported' and not exists(select 1 from rpn_cloud.passages p
          where p.workspace_id=corpus_id and p.id=source_id and p.paper_id=candidate and p.kind='text'
            and strpos(p.quote,options->>'quote')>0))
      then return null; end if;
  insert into rpn_cloud.literature_extractions(workspace_id,review_id,paper_id,field,state,citation_id,quote,quality,quality_note)
    values(corpus_id,rec,candidate,options->>'field',options->>'state',source_id,
      options->>'quote',options->>'quality',options->>'quality_note');
  delete from rpn_cloud.literature_syntheses s where s.workspace_id=corpus_id and s.review_id=rec;
  return 'true'::jsonb;
 end if;
 if operation='save_review_synthesis' then
  selected := options->'source_ids';
  if jsonb_typeof(selected)<>'array' or jsonb_array_length(selected) not between 1 and 24
     or (select count(*) from rpn_cloud.literature_syntheses s where s.workspace_id=corpus_id and s.review_id=rec)>=10
     or options->'snapshot'->'citation_ids' is distinct from selected
     or options->'snapshot'->>'protocol_revision' is distinct from
        (select r.current_revision::text from rpn_cloud.literature_reviews r
         where r.workspace_id=corpus_id and r.id=rec)
     or exists(select 1 from jsonb_array_elements_text(selected) c where not exists(
       select 1 from rpn_cloud.passages p join rpn_cloud.literature_review_papers d
         on d.workspace_id=p.workspace_id and d.paper_id=p.paper_id
       where p.workspace_id=corpus_id and p.id=c.value and d.review_id=rec)) then return null; end if;
  insert into rpn_cloud.literature_syntheses(workspace_id,review_id,snapshot,source_ids)
    values(corpus_id,rec,options->'snapshot',selected) returning id into rec;
  return jsonb_build_object('id',rec);
 end if;
 if operation='remove_review' then
  delete from rpn_cloud.literature_reviews r where r.workspace_id=corpus_id and r.id=rec;
  return to_jsonb(found);
 end if;
 return null;
end;
$$;
revoke all on function public.rpn_literature_records(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.rpn_literature_records(uuid,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
