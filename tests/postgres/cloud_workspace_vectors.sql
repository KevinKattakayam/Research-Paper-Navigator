\set ON_ERROR_STOP on
begin;
insert into auth.users(id) values ('88888888-8888-4888-8888-888888888888');
insert into auth.sessions(id,user_id) values
    ('99999999-9999-4999-8999-999999999999','88888888-8888-4888-8888-888888888888');
insert into rpn_cloud.workspaces(id,owner_id,slot,title)
values ('dddddddd-dddd-4ddd-8ddd-dddddddddddd','88888888-8888-4888-8888-888888888888',1,'Vector acceptance'),
       ('eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','88888888-8888-4888-8888-888888888888',2,'Other workspace');

set local role service_role;
select public.rpn_private_pdf_put('88888888-8888-4888-8888-888888888888',
    '99999999-9999-4999-8999-999999999999','dddddddd-dddd-4ddd-8ddd-dddddddddddd',
    encode(convert_to('%PDF-1.4 first vector source','UTF8'),'base64')) as first_doc \gset
select public.rpn_private_pdf_put('88888888-8888-4888-8888-888888888888',
    '99999999-9999-4999-8999-999999999999','dddddddd-dddd-4ddd-8ddd-dddddddddddd',
    encode(convert_to('%PDF-1.4 second vector source','UTF8'),'base64')) as second_doc \gset
select public.rpn_private_pdf_put('88888888-8888-4888-8888-888888888888',
    '99999999-9999-4999-8999-999999999999','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
    encode(convert_to('%PDF-1.4 foreign vector source','UTF8'),'base64')) as foreign_doc \gset
select set_config('rpn.test.first_doc', :'first_doc', true),
       set_config('rpn.test.second_doc', :'second_doc', true),
       set_config('rpn.test.foreign_doc', :'foreign_doc', true);

select public.rpn_publish_private_pdf_evidence('88888888-8888-4888-8888-888888888888',
    '99999999-9999-4999-8999-999999999999','dddddddd-dddd-4ddd-8ddd-dddddddddddd',:'first_doc',
    jsonb_build_object('sha256',encode(sha256(convert_to('%PDF-1.4 first vector source','UTF8')),'hex'),
        'pages','[{"page":1,"size":[300,200]}]'::jsonb,
        'passages','[{"ordinal":1,"page":1,"quote":"First scoped thermal evidence.","bbox":[1,2,150,20],"kind":"text"}]'::jsonb));
select public.rpn_publish_private_pdf_evidence('88888888-8888-4888-8888-888888888888',
    '99999999-9999-4999-8999-999999999999','dddddddd-dddd-4ddd-8ddd-dddddddddddd',:'second_doc',
    jsonb_build_object('sha256',encode(sha256(convert_to('%PDF-1.4 second vector source','UTF8')),'hex'),
        'pages','[{"page":1,"size":[300,200]}]'::jsonb,
        'passages','[{"ordinal":1,"page":1,"quote":"Second scoped thermal evidence.","bbox":[1,2,150,20],"kind":"text"}]'::jsonb));
select public.rpn_publish_private_pdf_evidence('88888888-8888-4888-8888-888888888888',
    '99999999-9999-4999-8999-999999999999','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',:'foreign_doc',
    jsonb_build_object('sha256',encode(sha256(convert_to('%PDF-1.4 foreign vector source','UTF8')),'hex'),
        'pages','[{"page":1,"size":[300,200]}]'::jsonb,
        'passages','[{"ordinal":1,"page":1,"quote":"Foreign scoped thermal evidence.","bbox":[1,2,150,20],"kind":"text"}]'::jsonb));

do $$
declare
    actor uuid := '88888888-8888-4888-8888-888888888888';
    session uuid := '99999999-9999-4999-8999-999999999999';
    workspace uuid := 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
    first_doc uuid := current_setting('rpn.test.first_doc')::uuid;
    second_doc uuid := current_setting('rpn.test.second_doc')::uuid;
    foreign_doc uuid := current_setting('rpn.test.foreign_doc')::uuid;
    thread uuid;
    first_citation text;
    second_citation text;
    vector real[] := array[1::real] || array_fill(0::real,array[767]);
begin
    select id into strict first_citation from rpn_cloud.passages where workspace_id = workspace
        and paper_id = (select id from rpn_cloud.papers where workspace_id = workspace and private_document_id = first_doc);
    select id into strict second_citation from rpn_cloud.passages where workspace_id = workspace
        and paper_id = (select id from rpn_cloud.papers where workspace_id = workspace and private_document_id = second_doc);
    if public.rpn_store_workspace_vector(actor,session,workspace,first_citation,vector,false) then
        raise exception 'vector stored without current explicit consent';
    end if;
    if not public.rpn_store_workspace_vector(actor,session,workspace,first_citation,vector,true)
        or not public.rpn_store_workspace_vector(actor,session,workspace,second_citation,vector,true) then
        raise exception 'consented server-verified vector was not stored';
    end if;
    if not exists (select from rpn_cloud.fixture_vectors v where v.workspace_id = workspace
        and v.citation_id = first_citation and v.external_consent_at is not null
        and v.external_consent_version = 'gemini-free-tier-2026-12') then
        raise exception 'vector consent provenance was not persisted';
    end if;
    if (select array_agg(r.id) from public.rpn_search_workspace_vectors(actor,session,workspace,vector,array[first_doc]) r)
        is distinct from array[first_citation]
        or (select array_agg(r.id) from public.rpn_search_workspace_vectors(actor,session,workspace,vector,array[second_doc]) r)
        is distinct from array[second_citation]
        or exists (select from public.rpn_search_workspace_vectors(actor,session,workspace,vector,array[foreign_doc]))
        or exists (select from public.rpn_search_workspace_vectors(actor,gen_random_uuid(),workspace,vector,array[first_doc])) then
        raise exception 'vector retrieval escaped source, workspace, or session scope';
    end if;
    if public.rpn_store_workspace_vector(actor,gen_random_uuid(),workspace,first_citation,vector,true)
        or has_function_privilege('anon','public.rpn_store_workspace_vector(uuid,uuid,uuid,text,real[],boolean)','execute') then
        raise exception 'invalid session or anonymous direct call was accepted';
    end if;
    thread := public.rpn_cloud_save_research_turn(actor,session,workspace,null,
        'What was the result?','Cited first result.',array[first_citation]);
    if thread is null or public.rpn_cloud_save_research_turn(actor,session,workspace,thread,
        'Can you compare?','Cited second result.',array[second_citation]) is distinct from thread then
        raise exception 'conversation follow-up was not stored';
    end if;
    if (select count(*) from public.rpn_cloud_research_history(actor,session,workspace)) <> 2
        or exists (select from public.rpn_cloud_research_history(actor,gen_random_uuid(),workspace))
        or public.rpn_cloud_save_research_turn(actor,session,'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',thread,
           'Invalid source scope','',array[first_citation]) is not null
        or has_function_privilege('authenticated',
           'public.rpn_cloud_save_research_turn(uuid,uuid,uuid,uuid,text,text,text[])','execute') then
        raise exception 'conversation storage or scope validation failed';
    end if;
    if not public.rpn_private_pdf_delete(actor,session,workspace,first_doc) then
        raise exception 'verified source PDF did not delete';
    end if;
    if (select array_agg(t.answer) from public.rpn_cloud_research_history(actor,session,workspace) t)
        is distinct from array['Cited second result.'] then
        raise exception 'source deletion retained a cited answer';
    end if;
    if not public.rpn_cloud_delete_research_thread(actor,session,workspace,thread) then
        raise exception 'conversation deletion failed';
    end if;
    if exists (select from public.rpn_cloud_research_history(actor,session,workspace)) then
        raise exception 'conversation deletion retained answers';
    end if;
    if exists (select from public.rpn_search_workspace_vectors(actor,session,workspace,vector,array[first_doc])) then
        raise exception 'document deletion retained an external vector: paper rows %, vector rows %',
            (select count(*) from rpn_cloud.papers where workspace_id = workspace),
            (select count(*) from rpn_cloud.fixture_vectors where workspace_id = workspace);
    end if;
end $$;
rollback;
