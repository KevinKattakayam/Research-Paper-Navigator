\set ON_ERROR_STOP on
insert into auth.users values ('22222222-2222-4222-8222-222222222222');
select set_config('request.jwt.claim.sub', '22222222-2222-4222-8222-222222222222', false);
set role authenticated;
select set_config('rpn_test.second_workspace', id::text, false) from public.rpn_create_workspace('Independent evidence');
reset role;

insert into rpn_cloud.papers (workspace_id, id, filename, parser_version, page_count, provenance)
select id, repeat('a', 64), 'synthetic.pdf', '1', 2, 'authored_fixture'
from rpn_cloud.workspaces where title in ('Reused slot', 'Independent evidence');
insert into rpn_cloud.passages (workspace_id, paper_id, parser_version, page_count, ordinal, page, bbox, kind, quote)
select p.workspace_id, p.id, p.parser_version, p.page_count, 1, 2, array[10,20,30,40], 'text',
       case when w.title = 'Reused slot' then 'First exact quotation.' else 'Second exact quotation.' end
from rpn_cloud.papers p join rpn_cloud.workspaces w on w.id = p.workspace_id;

select set_config('rpn_test.paper_workspace', id::text, false) from rpn_cloud.workspaces where title = 'Reused slot';
set role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', false);
do $$
declare
    mine uuid := current_setting('rpn_test.paper_workspace')::uuid;
    other uuid := current_setting('rpn_test.second_workspace')::uuid;
    citation text := repeat('a', 64) || '.1.1';
    entry record;
begin
    if (select count(*) from public.rpn_list_papers(mine)) <> 1 then raise exception 'catalogue read failed'; end if;
    select * into strict entry from public.rpn_read_citation(mine, citation);
    if entry.quote <> 'First exact quotation.' or entry.page <> 2 or entry.bbox <> array[10,20,30,40]::double precision[] then
        raise exception 'citation was changed or resolved to another workspace';
    end if;
    if exists(select 1 from public.rpn_list_papers(other))
       or exists(select 1 from public.rpn_read_citation(other, citation))
       or exists(select 1 from rpn_cloud.passages where workspace_id = other) then
        raise exception 'cross-workspace corpus access succeeded';
    end if;
    begin
        update rpn_cloud.passages set quote = 'tampered';
        raise exception 'citation was changed by the reader';
    exception when insufficient_privilege then null;
    end;
    begin
        perform public.rpn_delete_workspace(mine);
        raise exception 'an occupied workspace was removed without an object cleanup workflow';
    exception when foreign_key_violation then null;
    end;
end
$$;
reset role;

do $$
declare mine uuid := current_setting('rpn_test.paper_workspace')::uuid;
begin
    begin
        insert into rpn_cloud.passages (workspace_id,paper_id,parser_version,page_count,ordinal,page,bbox,kind,quote)
        values (mine,repeat('a',64),'1',2,2,3,array[10,20,30,40],'text','Invalid page');
        raise exception 'out-of-range citation was stored';
    exception when check_violation then null;
    end;
    begin
        insert into rpn_cloud.passages (workspace_id,paper_id,parser_version,page_count,ordinal,page,bbox,kind,quote)
        values (mine,repeat('a',64),'2',2,2,1,array[10,20,30,40],'text','Invalid parser version');
        raise exception 'invalid parser version was accepted';
    exception when foreign_key_violation then null;
    end;
end
$$;
