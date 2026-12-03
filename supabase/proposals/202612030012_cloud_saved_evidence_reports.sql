-- Store citation links and report metadata without copying private PDF excerpts.
begin;

create table rpn_cloud.evidence_reports (
    id uuid primary key default gen_random_uuid(),
    workspace_id uuid not null references rpn_cloud.workspaces(id) on delete cascade,
    slot smallint not null check (slot between 1 and 12),
    title text not null check (length(title) between 1 and 100 and title = btrim(title)),
    query text not null check (length(query) between 1 and 300 and query = btrim(query)),
    source_count smallint not null check (source_count between 1 and 8),
    created_at timestamptz not null default now(),
    unique (workspace_id, slot),
    unique (workspace_id, id)
);

create table rpn_cloud.evidence_report_items (
    workspace_id uuid not null,
    report_id uuid not null,
    citation_id text not null,
    ordinal smallint not null check (ordinal between 1 and 8),
    primary key (report_id, ordinal),
    unique (report_id, citation_id),
    foreign key (workspace_id, report_id) references rpn_cloud.evidence_reports(workspace_id,id) on delete cascade,
    foreign key (workspace_id, citation_id) references rpn_cloud.passages(workspace_id,id) on delete cascade
);
create index evidence_report_item_source on rpn_cloud.evidence_report_items(workspace_id, citation_id);

alter table rpn_cloud.evidence_reports enable row level security;
alter table rpn_cloud.evidence_reports force row level security;
alter table rpn_cloud.evidence_report_items enable row level security;
alter table rpn_cloud.evidence_report_items force row level security;
revoke all on rpn_cloud.evidence_reports, rpn_cloud.evidence_report_items from public, anon, authenticated, service_role;
grant select, insert, delete on rpn_cloud.evidence_reports to authenticated;
grant select, insert on rpn_cloud.evidence_report_items to authenticated;
create policy report_owner on rpn_cloud.evidence_reports to authenticated
    using (exists (select 1 from rpn_cloud.workspaces w where w.id = workspace_id and w.owner_id = (select auth.uid())))
    with check (exists (select 1 from rpn_cloud.workspaces w where w.id = workspace_id and w.owner_id = (select auth.uid())));
create policy report_item_owner on rpn_cloud.evidence_report_items to authenticated
    using (exists (select 1 from rpn_cloud.evidence_reports r
                   where r.id = report_id and r.workspace_id = evidence_report_items.workspace_id))
    with check (exists (select 1 from rpn_cloud.evidence_reports r
                        where r.id = report_id and r.workspace_id = evidence_report_items.workspace_id));

create function public.rpn_save_evidence_report(corpus_id uuid, report_title text, query_text text)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
    citation_ids text[];
    next_slot smallint;
    saved_id uuid;
begin
    if not exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = auth.uid()) then
        return null;
    end if;
    report_title := btrim(report_title);
    query_text := btrim(query_text);
    if report_title is null or query_text is null
        or length(report_title) not between 1 and 100 or length(query_text) not between 1 and 300 then
        raise exception using errcode = '22023', message = 'Report title or query is outside its bounds.';
    end if;
    select array_agg(found.id) into citation_ids from public.rpn_search_workspace_evidence(corpus_id,query_text,8) found;
    if citation_ids is null then
        return null;
    end if;
    perform pg_advisory_xact_lock(hashtextextended('rpn_evidence_reports:' || corpus_id::text, 0));
    select s into next_slot from generate_series(1,12) s
        where not exists (select 1 from rpn_cloud.evidence_reports r where r.workspace_id = corpus_id and r.slot = s)
        order by s limit 1;
    if next_slot is null then
        raise exception using errcode = 'P0001', message = 'Evidence report quota reached.';
    end if;
    insert into rpn_cloud.evidence_reports(workspace_id,slot,title,query,source_count)
        values(corpus_id,next_slot,report_title,query_text,cardinality(citation_ids)) returning id into saved_id;
    insert into rpn_cloud.evidence_report_items(workspace_id,report_id,citation_id,ordinal)
        select corpus_id,saved_id,citation_id,ordinal from unnest(citation_ids) with ordinality source(citation_id,ordinal);
    return saved_id;
end;
$$;

create function public.rpn_list_evidence_reports(corpus_id uuid)
returns table (id uuid, title text, query text, source_count smallint, created_at timestamptz)
language sql stable security invoker set search_path = '' as $$
    select r.id,r.title,r.query,r.source_count,r.created_at
    from rpn_cloud.evidence_reports r where r.workspace_id = corpus_id order by r.created_at desc,r.id;
$$;

create function public.rpn_get_evidence_report(corpus_id uuid, target_id uuid)
returns jsonb language sql stable security invoker set search_path = '' as $$
    select jsonb_build_object(
        'id',r.id,'title',r.title,'query',r.query,'source_count',r.source_count,'created_at',r.created_at,
        'evidence',coalesce((
            select jsonb_agg(jsonb_build_object(
                'id',p.id,'paper_id',p.paper_id,'page',p.page,'bbox',p.bbox,'section',p.section,'kind',p.kind,
                'quote',p.quote,'provenance',d.provenance,'document_id',d.private_document_id
            ) order by i.ordinal)
            from rpn_cloud.evidence_report_items i
            join rpn_cloud.passages p on p.workspace_id = i.workspace_id and p.id = i.citation_id
            join rpn_cloud.papers d on d.workspace_id = p.workspace_id and d.id = p.paper_id
            where i.report_id = r.id and i.workspace_id = r.workspace_id
        ),'[]'::jsonb))
    from rpn_cloud.evidence_reports r where r.workspace_id = corpus_id and r.id = target_id;
$$;

create function public.rpn_delete_evidence_report(corpus_id uuid,target_id uuid)
returns boolean language sql volatile security invoker set search_path = '' as $$
    with removed as (
        delete from rpn_cloud.evidence_reports r where r.workspace_id = corpus_id and r.id = target_id returning r.id
    ) select exists (select 1 from removed);
$$;

revoke all on function public.rpn_save_evidence_report(uuid,text,text),
    public.rpn_list_evidence_reports(uuid), public.rpn_get_evidence_report(uuid,uuid),
    public.rpn_delete_evidence_report(uuid,uuid) from public, anon, authenticated, service_role;
grant execute on function public.rpn_save_evidence_report(uuid,text,text),
    public.rpn_list_evidence_reports(uuid), public.rpn_get_evidence_report(uuid,uuid),
    public.rpn_delete_evidence_report(uuid,uuid) to authenticated;

commit;
