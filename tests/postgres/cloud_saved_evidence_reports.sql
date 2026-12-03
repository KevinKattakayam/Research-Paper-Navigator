\set ON_ERROR_STOP on
begin;
insert into rpn_cloud.papers(workspace_id,id,filename,parser_version,page_count,provenance)
values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',repeat('e',64),'report.pdf','100',1,'authored_fixture');
insert into rpn_cloud.passages(workspace_id,paper_id,parser_version,page_count,ordinal,page,bbox,kind,quote)
values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',repeat('e',64),'100',1,1,1,array[1,1,10,10],'text','A verified quartz result.');
set local role authenticated;
set local request.jwt.claim.sub = '66666666-6666-4666-8666-666666666666';
select public.rpn_save_evidence_report('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Quartz methods','quartz') as saved \gset
select set_config('rpn_test.report_id', :'saved', true);
do $$
declare
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    saved uuid := current_setting('rpn_test.report_id')::uuid;
begin
    if public.rpn_get_evidence_report(workspace,saved)->'evidence'->0->>'quote'
        is distinct from 'A verified quartz result.' then
        raise exception 'Saved report did not preserve exact evidence';
    end if;
    if (select count(*) from public.rpn_list_evidence_reports(workspace)) <> 1 then
        raise exception 'Saved report not listed';
    end if;
    for j in 1..11 loop
        perform public.rpn_save_evidence_report(workspace,'Quartz replication','quartz');
    end loop;
    begin
        perform public.rpn_save_evidence_report(workspace,'Beyond quota','quartz');
        raise exception 'Missing quota' using errcode='22023';
    exception when raise_exception then null;
    end;
end $$;
set local request.jwt.claim.sub = '88888888-8888-4888-8888-888888888888';
do $$
declare
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    saved uuid := current_setting('rpn_test.report_id')::uuid;
begin
    if public.rpn_get_evidence_report(workspace,saved) is not null
        or public.rpn_delete_evidence_report(workspace,saved)
        or public.rpn_save_evidence_report(workspace,'Other account','quartz') is not null
        or exists(select 1 from public.rpn_list_evidence_reports(workspace)) then
        raise exception 'Cross-account report access was allowed';
    end if;
end $$;
reset role;
delete from rpn_cloud.papers where id=repeat('e',64);
set local role authenticated;
set local request.jwt.claim.sub = '66666666-6666-4666-8666-666666666666';
do $$
declare
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    saved uuid := current_setting('rpn_test.report_id')::uuid;
    remaining jsonb := public.rpn_get_evidence_report(workspace,saved);
begin
    if remaining->'evidence' is distinct from '[]'::jsonb or remaining->>'source_count' is distinct from '1' then
        raise exception 'Deleting a paper must remove its evidence without erasing the original count';
    end if;
    if not public.rpn_delete_evidence_report(workspace,saved) then raise exception 'Owner cannot delete report'; end if;
end $$;
rollback;
