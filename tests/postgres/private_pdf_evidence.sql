\set ON_ERROR_STOP on
begin;
insert into auth.users(id) values ('66666666-6666-4666-8666-666666666666');
insert into auth.sessions(id,user_id) values ('77777777-7777-4777-8777-777777777777','66666666-6666-4666-8666-666666666666');
insert into rpn_cloud.workspaces (id, owner_id, slot, title)
values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','66666666-6666-4666-8666-666666666666',1,'Evidence workspace');

set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    document uuid;
    source_hash text := encode(sha256(decode('JVBERi1maXh0dXJl', 'base64')), 'hex');
    manifest jsonb := ('{"sha256":"' || source_hash || '","pages":[{"page":1,"size":[420,300]}],"passages":'
        || '[{"ordinal":1,"page":1,"bbox":[10,20,30,40],"kind":"text","quote":"Exact test line"}]}')::jsonb;
begin
    document := public.rpn_private_pdf_put(actor, session, workspace, 'JVBERi1maXh0dXJl');
    begin
        perform public.rpn_publish_private_pdf_evidence(actor, session, workspace, document,
            manifest || '{"sha256":"wrong"}'::jsonb);
        raise exception 'wrong source accepted' using errcode = 'XX000';
    exception when invalid_parameter_value then null;
    end;
    begin
        perform public.rpn_publish_private_pdf_evidence(actor, session, workspace, document,
            jsonb_set(manifest, '{passages,0,bbox}', '[1,2,900,950]'));
        raise exception 'invalid geometry accepted' using errcode = 'XX000';
    exception when invalid_parameter_value then null;
    end;
    if public.rpn_publish_private_pdf_evidence(actor, session, workspace, document, manifest)
        is distinct from source_hash then raise exception 'binding failed'; end if;
    if public.rpn_publish_private_pdf_evidence(actor, session, workspace, document, manifest)
        is distinct from source_hash then raise exception 'retry failed'; end if;
    if (select provenance from rpn_cloud.papers where workspace_id = workspace and id = source_hash)
        is distinct from 'server_verified' then raise exception 'wrong provenance'; end if;
    perform set_config('rpn_test.evidence_document', document::text, true);
end $$;
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', '66666666-6666-4666-8666-666666666666', true);
do $$
declare
    citation text := encode(sha256(decode('JVBERi1maXh0dXJl', 'base64')), 'hex') || '.100.1';
    entry record;
begin
    select * into strict entry from public.rpn_read_citation('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', citation);
    if entry.quote <> 'Exact test line' or entry.page <> 1 or entry.bbox <> array[10,20,30,40]::double precision[] then
        raise exception 'exact stored citation did not resolve';
    end if;
    if (select id from public.rpn_search_workspace_evidence(
        'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'test line')) is distinct from citation then
        raise exception 'lexical retrieval did not find the exact citation';
    end if;
    if exists (select from public.rpn_search_workspace_evidence(
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'test line')) then
        raise exception 'lexical retrieval crossed the workspace boundary';
    end if;
end $$;
reset role;
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    document uuid := current_setting('rpn_test.evidence_document')::uuid;
begin
    if not public.rpn_private_pdf_delete(actor, session, workspace, document) then
        raise exception 'linked PDF deletion failed';
    end if;
    if exists (select 1 from rpn_cloud.papers where workspace_id = workspace) then
        raise exception 'deleted PDF retained catalogue evidence';
    end if;
    if public.rpn_publish_private_pdf_evidence(actor, session, workspace, document, '{}'::jsonb) is not null then
        raise exception 'deleted PDF accepted new evidence';
    end if;
end $$;
reset role;
do $$ begin
    if exists (select 1 from rpn_cloud.passages where workspace_id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb') then
        raise exception 'linked citations were not cleared';
    end if;
end $$;
rollback;
