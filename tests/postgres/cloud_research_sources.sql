\set ON_ERROR_STOP on
begin;
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    bytes bytea := convert_to('%PDF-Research desk fixture', 'UTF8');
    digest text := encode(sha256(bytes), 'hex');
    document uuid;
begin
    document := public.rpn_private_pdf_put(actor, session, workspace, encode(bytes, 'base64'));
    perform public.rpn_publish_private_pdf_evidence(actor, session, workspace, document,
        jsonb_build_object('sha256', digest, 'pages', '[{"page":1,"size":[300,200]}]'::jsonb,
            'passages', '[{"ordinal":1,"page":1,"quote":"The random seed was 73.","bbox":[1,2,40,20],"kind":"text"}]'::jsonb));
    perform set_config('rpn_test.document', document::text, true);
    perform set_config('rpn_test.paper', digest, true);
end $$;
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', '66666666-6666-4666-8666-666666666666', true);
do $$
declare
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    document uuid := current_setting('rpn_test.document')::uuid;
    paper text := current_setting('rpn_test.paper');
begin
    if (select document_id from public.rpn_cloud_research_catalogue(workspace) where id = paper) is distinct from document
        or (select quote from public.rpn_cloud_reporting_sources(workspace, paper)) is distinct from 'The random seed was 73.'
        or (select id from public.rpn_search_selected_evidence(workspace, 'random seed', array[document]))
            is distinct from paper || '.100.1'
        or exists (select from public.rpn_search_selected_evidence(workspace, 'random seed', array[gen_random_uuid()])) then
        raise exception 'Invalid workspace source scope or citation';
    end if;
    perform set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',true);
    if exists (select from public.rpn_cloud_research_catalogue(workspace))
        or exists (select from public.rpn_cloud_reporting_sources(workspace, paper))
        or exists (select from public.rpn_search_selected_evidence(workspace, 'random seed', array[document]))
        or has_function_privilege('anon','public.rpn_cloud_reporting_sources(uuid,text)','execute') then
        raise exception 'Research desk exposed another workspace';
    end if;
end $$;
rollback;
