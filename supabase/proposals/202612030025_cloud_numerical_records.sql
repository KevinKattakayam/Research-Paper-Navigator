begin;
create table rpn_cloud.numerical_records (
    id uuid primary key default gen_random_uuid(),
    workspace_id uuid not null references rpn_cloud.workspaces(id) on delete cascade,
    first_source text not null,
    second_source text,
    snapshot jsonb not null check (jsonb_typeof(snapshot) = 'object' and octet_length(snapshot::text) <= 65536),
    created_at timestamptz not null default clock_timestamp(),
    foreign key (workspace_id,first_source) references rpn_cloud.passages(workspace_id,id) on delete cascade,
    foreign key (workspace_id,second_source) references rpn_cloud.passages(workspace_id,id) on delete cascade
);
create index numerical_workspace_order on rpn_cloud.numerical_records(workspace_id,created_at desc);
alter table rpn_cloud.numerical_records enable row level security;
alter table rpn_cloud.numerical_records force row level security;
revoke all on rpn_cloud.numerical_records from public, anon, authenticated, service_role;
grant select, insert, delete on rpn_cloud.numerical_records to service_role;

create function public.rpn_cloud_numerical_records(actor_id uuid, actor_session uuid, corpus_id uuid,
    snapshot jsonb default null, sources text[] default null, remove_id uuid default null)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
    saved uuid;
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id=corpus_id and w.owner_id=actor_id) then
        return null;
    end if;
    if remove_id is not null then
        delete from rpn_cloud.numerical_records r where r.workspace_id=corpus_id and r.id=remove_id;
        return to_jsonb(found);
    end if;
    if snapshot is null then
        return coalesce((select jsonb_agg(r.snapshot || jsonb_build_object('id',r.id,'created_at',r.created_at)
            order by r.created_at desc,r.id) from (select n.* from rpn_cloud.numerical_records n
            where n.workspace_id=corpus_id order by n.created_at desc,n.id limit 20) r),'[]'::jsonb);
    end if;
    if sources is null or cardinality(sources) not between 1 and 2 or array_position(sources,null) is not null
        or exists (select 1 from unnest(sources) as source where not exists (
            select 1 from rpn_cloud.passages p join rpn_cloud.papers d
              on d.workspace_id=p.workspace_id and d.id=p.paper_id
            where p.workspace_id=corpus_id and p.id=source and d.provenance='server_verified')) then
        return null;
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_numerical:' || corpus_id::text,0));
    if (select count(*) from rpn_cloud.numerical_records n where n.workspace_id=corpus_id) >= 60 then return null; end if;
    insert into rpn_cloud.numerical_records(workspace_id,first_source,second_source,snapshot)
    values(corpus_id,sources[1],sources[2],snapshot) returning id into saved;
    return jsonb_build_object('id',saved);
end;
$$;
revoke all on function public.rpn_cloud_numerical_records(uuid,uuid,uuid,jsonb,text[],uuid)
    from public,anon,authenticated,service_role;
grant execute on function public.rpn_cloud_numerical_records(uuid,uuid,uuid,jsonb,text[],uuid) to service_role;
notify pgrst, 'reload schema';
commit;
