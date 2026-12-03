-- Owner-scoped corpus metadata and exact passage reads. Writes are reserved for a future reviewed ingestion worker.
begin;

create table rpn_cloud.papers (
    workspace_id uuid not null references rpn_cloud.workspaces(id) on delete restrict,
    id text not null check (id ~ '^[0-9a-f]{64}$'),
    filename text not null check (pg_catalog.char_length(filename) between 1 and 255),
    title text check (pg_catalog.char_length(title) <= 500),
    authors text check (pg_catalog.char_length(authors) <= 500),
    doi text check (pg_catalog.char_length(doi) <= 250 and doi ~ '^10\.[0-9]{4,9}/[^[:space:]]+$'),
    parser_version text not null check (parser_version ~ '^[0-9]{1,6}$'),
    page_count int not null check (page_count between 1 and 250),
    provenance text not null check (provenance in ('authored_fixture', 'server_verified', 'client_extracted')),
    created_at timestamptz not null default pg_catalog.now(),
    primary key (workspace_id, id),
    unique (workspace_id, id, parser_version, page_count)
);

create table rpn_cloud.passages (
    workspace_id uuid not null,
    paper_id text not null,
    parser_version text not null,
    page_count int not null,
    ordinal int not null check (ordinal between 1 and 10000),
    id text generated always as (paper_id || '.' || parser_version || '.' || ordinal::text) stored,
    page int not null check (page between 1 and page_count),
    bbox double precision[] not null check (
        pg_catalog.array_ndims(bbox) = 1 and pg_catalog.array_lower(bbox, 1) = 1
        and pg_catalog.cardinality(bbox) = 4 and pg_catalog.array_position(bbox, null) is null
        and bbox[1] between -1000000 and 1000000 and bbox[2] between -1000000 and 1000000
        and bbox[3] between -1000000 and 1000000 and bbox[4] between -1000000 and 1000000
        and bbox[1] < bbox[3] and bbox[2] < bbox[4]
    ),
    section text check (pg_catalog.char_length(section) <= 160),
    kind text not null check (kind in ('text', 'heading', 'figure_caption', 'table_caption')),
    quote text not null check (pg_catalog.char_length(quote) between 1 and 16000),
    primary key (workspace_id, id),
    foreign key (workspace_id, paper_id, parser_version, page_count)
        references rpn_cloud.papers(workspace_id, id, parser_version, page_count) on delete cascade
);
create index passage_paper_order on rpn_cloud.passages (workspace_id, paper_id, ordinal);

alter table rpn_cloud.papers enable row level security;
alter table rpn_cloud.papers force row level security;
alter table rpn_cloud.passages enable row level security;
alter table rpn_cloud.passages force row level security;
revoke all on rpn_cloud.papers, rpn_cloud.passages from public, anon, authenticated, service_role;
grant select on rpn_cloud.papers, rpn_cloud.passages to authenticated;

create policy owner_read on rpn_cloud.papers for select to authenticated
    using (exists (select 1 from rpn_cloud.workspaces w where w.id = workspace_id));
create policy owner_read on rpn_cloud.passages for select to authenticated
    using (exists (select 1 from rpn_cloud.workspaces w where w.id = workspace_id));

create function public.rpn_list_papers(corpus_id uuid, page_offset int default 0)
returns table (id text, filename text, title text, authors text, doi text, page_count int, provenance text, created_at timestamptz)
language sql stable security invoker set search_path = ''
as $$
    select p.id, p.filename, p.title, p.authors, p.doi, p.page_count, p.provenance, p.created_at
    from rpn_cloud.papers as p
    where p.workspace_id = corpus_id and page_offset between 0 and 1000
    order by p.created_at desc, p.id
    offset greatest(page_offset, 0) limit 25;
$$;

create function public.rpn_read_citation(corpus_id uuid, citation_id text)
returns table (id text, paper_id text, page int, bbox double precision[], section text, kind text, quote text, provenance text)
language sql stable security invoker set search_path = ''
as $$
    select s.id, s.paper_id, s.page, s.bbox, s.section, s.kind, s.quote, p.provenance
    from rpn_cloud.passages as s
    join rpn_cloud.papers as p on p.workspace_id = s.workspace_id and p.id = s.paper_id
    where s.workspace_id = corpus_id and s.id = citation_id;
$$;

revoke execute on function public.rpn_list_papers(uuid, int), public.rpn_read_citation(uuid, text)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_list_papers(uuid, int), public.rpn_read_citation(uuid, text) to authenticated;

commit;
