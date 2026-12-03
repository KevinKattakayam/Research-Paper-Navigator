-- Only the confined parser's trusted worker may call the evidence publication RPC.
begin;
alter table rpn_cloud.private_pdfs add unique (workspace_id, id);
alter table rpn_cloud.papers add column private_document_id uuid;
alter table rpn_cloud.papers add unique (workspace_id, private_document_id);
alter table rpn_cloud.papers add foreign key (workspace_id, private_document_id)
    references rpn_cloud.private_pdfs(workspace_id, id) on delete cascade;

grant select, insert, delete on rpn_cloud.papers to service_role;
grant insert on rpn_cloud.passages to service_role;

create function public.rpn_publish_private_pdf_evidence(
    actor_id uuid, actor_session uuid, corpus_id uuid, document_id uuid, manifest jsonb)
returns text language plpgsql security invoker set search_path = '' as $$
declare
    source_hash text;
    page_total integer;
begin
    select encode(sha256(p.content), 'hex') into source_hash
    from rpn_cloud.private_pdfs p join rpn_cloud.workspaces w on w.id = p.workspace_id
    where p.id = document_id and p.workspace_id = corpus_id and w.owner_id = actor_id
        and p.deleted_at is null and rpn_cloud.private_pdf_active_session(actor_id, actor_session)
    for update of p;
    if not found then return null; end if;

    if manifest is null or octet_length(manifest::text) > 1048576
        or jsonb_typeof(manifest->'pages') is distinct from 'array'
        or jsonb_typeof(manifest->'passages') is distinct from 'array'
        or manifest->>'sha256' is distinct from source_hash then
        raise exception using errcode = '22023', message = 'Evidence manifest identity or shape is invalid.';
    end if;
    page_total := jsonb_array_length(manifest->'pages');
    if page_total not between 1 and 12 or jsonb_array_length(manifest->'passages') not between 1 and 512 then
        raise exception using errcode = '22023', message = 'Evidence manifest exceeds the parser bounds.';
    end if;
    if exists (
        select 1 from jsonb_array_elements(manifest->'pages') with ordinality as p(page, n)
        where (p.page->>'page')::int is distinct from p.n
            or not coalesce((p.page->'size'->>0)::float8 between 1 and 2000, false)
            or not coalesce((p.page->'size'->>1)::float8 between 1 and 2000, false)
    ) or exists (
        select 1 from jsonb_array_elements(manifest->'passages') with ordinality as l(line, n)
        where (l.line->>'ordinal')::int is distinct from l.n
            or not coalesce((l.line->>'page')::int between 1 and page_total, false)
            or not coalesce((l.line->'bbox'->>0)::float8 >= 0 and (l.line->'bbox'->>1)::float8 >= 0
                and (l.line->'bbox'->>2)::float8 <= (manifest->'pages'->((l.line->>'page')::int - 1)->'size'->>0)::float8
                and (l.line->'bbox'->>3)::float8 <= (manifest->'pages'->((l.line->>'page')::int - 1)->'size'->>1)::float8, false)
    ) then
        raise exception using errcode = '22023', message = 'Evidence manifest page geometry is invalid.';
    end if;

    -- Source verification and preservation of the parser version are required on retries.
    if exists (select 1 from rpn_cloud.papers
               where workspace_id = corpus_id and id = source_hash
                   and private_document_id = document_id and parser_version = '100') then
        return source_hash;
    end if;
    insert into rpn_cloud.papers
        (workspace_id,id,filename,parser_version,page_count,provenance,private_document_id)
    values (corpus_id,source_hash,'document.pdf','100',page_total,'server_verified',document_id);
    insert into rpn_cloud.passages
        (workspace_id,paper_id,parser_version,page_count,ordinal,page,bbox,section,kind,quote)
    select corpus_id,source_hash,'100',page_total,row.ordinal,row.page,row.bbox,row.section,row.kind,row.quote
    from jsonb_to_recordset(manifest->'passages') as row(
        ordinal int, page int, bbox double precision[], section text, kind text, quote text);
    return source_hash;
end;
$$;
revoke all on function public.rpn_publish_private_pdf_evidence(uuid,uuid,uuid,uuid,jsonb)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_publish_private_pdf_evidence(uuid,uuid,uuid,uuid,jsonb) to service_role;

create function rpn_cloud.remove_private_pdf_evidence()
returns trigger language plpgsql security invoker set search_path = '' as $$
begin
    delete from rpn_cloud.papers where workspace_id = new.workspace_id and private_document_id = new.id;
    return new;
end;
$$;
revoke all on function rpn_cloud.remove_private_pdf_evidence() from public, anon, authenticated;
create trigger private_pdf_evidence_erase after update of deleted_at on rpn_cloud.private_pdfs
    for each row when (old.deleted_at is null and new.deleted_at is not null)
    execute function rpn_cloud.remove_private_pdf_evidence();
commit;
