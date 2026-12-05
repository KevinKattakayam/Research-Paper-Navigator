\set ON_ERROR_STOP on
begin;
insert into auth.users(id) values ('88888888-8888-4888-8888-888888888888'), ('77777777-7777-4777-8777-777777777777');
insert into auth.sessions(id,user_id) values
    ('99999999-9999-4999-8999-999999999999','88888888-8888-4888-8888-888888888888'),
    ('66666666-6666-4666-8666-666666666666','77777777-7777-4777-8777-777777777777');
insert into rpn_cloud.workspaces(id,owner_id,slot,title)
values ('dddddddd-dddd-4ddd-8ddd-dddddddddddd','88888888-8888-4888-8888-888888888888',1,'BGE acceptance');

set local role service_role;
do $$
declare
    actor uuid := '88888888-8888-4888-8888-888888888888';
    session uuid := '99999999-9999-4999-8999-999999999999';
    other_actor uuid := '77777777-7777-4777-8777-777777777777';
    other_session uuid := '66666666-6666-4666-8666-666666666666';
    workspace uuid := 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
    pdf bytea := convert_to('%PDF-1.4 BGE source','UTF8');
    document uuid;
    manifest jsonb;
    citation text;
    vector real[] := array[1::real] || array_fill(0::real,array[767]);
    vectors jsonb;
    started timestamptz;
    claim_left uuid;
    claim_right uuid;
    gap_id uuid;
begin
    document := public.rpn_private_pdf_put(actor,session,workspace,encode(pdf,'base64'));
    perform public.rpn_publish_private_pdf_evidence(actor,session,workspace,document,
        jsonb_build_object('sha256',encode(sha256(pdf),'hex'),'pages','[{"page":1,"size":[300,200]}]'::jsonb,
        'passages','[{"ordinal":1,"page":1,"quote":"The thermal experiment reports the exact baseline temperature for the controlled trial.","bbox":[1,2,150,20],"kind":"text"}]'::jsonb));
    manifest := public.rpn_bge_document_sources(actor,session,workspace,document);
    citation := manifest #>> '{sources,0,id}';
    started := (manifest ->> 'started_at')::timestamptz;
    if citation is null or public.rpn_bge_document_sources(other_actor,other_session,workspace,document) is not null
        or has_function_privilege('authenticated','public.rpn_bge_document_sources(uuid,uuid,uuid,uuid)','execute') then
        raise exception 'document scope or direct access failed';
    end if;
    vectors := jsonb_build_object(citation, to_jsonb(vector));
    if public.rpn_bge_store(actor,session,workspace,document,vectors,started,false)
        or not public.rpn_bge_store(actor,session,workspace,document,vectors,started,true)
        or not public.rpn_bge_reserve(actor,session,workspace,24000)
        or not public.rpn_bge_reserve(actor,session,workspace,24000)
        or public.rpn_bge_reserve(actor,session,workspace,1)
        or public.rpn_bge_reserve(other_actor,other_session,workspace,1) then
        raise exception 'document store, external consent or budget failed';
    end if;
    if (select id from public.rpn_bge_search(actor,session,workspace,vector,array[document])) is distinct from citation
        or exists(select from public.rpn_bge_search(other_actor,other_session,workspace,vector,array[document])) then
        raise exception 'dense search failed exact citation or independent account scope';
    end if;
    manifest := public.rpn_bge_document_sources(actor,session,workspace,document);
    if manifest ->> 'indexed' <> '1' or manifest -> 'indexed_ids' <> jsonb_build_array(citation) then
        raise exception 'index status did not report the exact searchable citation ID';
    end if;
    if not public.rpn_bge_remove(actor,session,workspace,document) then
        raise exception 'could not revoke an owned index';
    end if;
    if public.rpn_bge_store(actor,session,workspace,document,vectors,started,true)
        or public.rpn_bge_index_state(actor,session,workspace,array[document]) <> 0 then
        raise exception 'revocation or in-flight store handling failed';
    end if;
    if not public.rpn_bge_store(actor,session,workspace,document,vectors,clock_timestamp(),true) then
        raise exception 'revoked paper could not be indexed with renewed consent';
    end if;
    manifest := public.rpn_bge_document_sources(actor,session,workspace,document);
    if manifest ->> 'indexed' <> '1' or manifest -> 'indexed_ids' <> jsonb_build_array(citation)
        or public.rpn_bge_index_state(actor,session,workspace,array[document]) <> 1 then
        raise exception 'index source manifest and hybrid retrieval counts diverged';
    end if;
    if public.rpn_cloud_numerical_records(actor,session,workspace,'{"result":{"value":"23"}}',array[citation]) is null
        or public.rpn_cloud_numerical_records(other_actor,other_session,workspace) is not null then
        raise exception 'numerical record ownership failed';
    end if;
    if jsonb_array_length(public.rpn_cloud_numerical_records(actor,session,workspace)) <> 1 then
        raise exception 'calculation did not persist';
    end if;
    claim_left := (public.rpn_cloud_claim_graph(actor,session,workspace,'save',jsonb_build_object(
        'citation_id',citation,'statement','The thermal experiment reports the exact baseline temperature',
        'context','{"metric":"temperature"}'::jsonb)) ->> 'id')::uuid;
    claim_right := (public.rpn_cloud_claim_graph(actor,session,workspace,'save',jsonb_build_object(
        'citation_id',citation,'statement','exact baseline temperature for the controlled trial.',
        'context','{}'::jsonb)) ->> 'id')::uuid;
    if claim_left is null or claim_right is null
        or public.rpn_cloud_claim_graph(other_actor,other_session,workspace,'list','{}') is not null
        or public.rpn_cloud_claim_graph(actor,session,workspace,'save',jsonb_build_object(
            'citation_id',citation,'statement','The thermal experiment reports the exact baseline temperature',
            'context','{"metric":"fabricated"}'::jsonb)) ->> 'existing' <> 'true'
        or public.rpn_cloud_claim_graph(actor,session,workspace,'save',jsonb_build_object(
            'citation_id',citation,'statement','The paper fabricated a clinical measure in the exact baseline.',
            'context','{}'::jsonb)) is not null
        or has_function_privilege('anon','public.rpn_cloud_claim_graph(uuid,uuid,uuid,text,jsonb)','execute') then
        raise exception 'claim provenance, idempotency or direct access checks failed';
    end if;
    if public.rpn_cloud_claim_graph(actor,session,workspace,'review',jsonb_build_object('claim_id',claim_left,
        'decision','confirmed','note','Confirmed the verbatim report.')) is distinct from 'true'::jsonb
        or public.rpn_cloud_claim_graph(actor,session,workspace,'link',jsonb_build_object('source_id',claim_left,
            'target_id',claim_right,'relationship','qualifies','note','Shared study scope.')) is distinct from 'true'::jsonb then
        raise exception 'claim review or graph link failed';
    end if;
    if jsonb_array_length(public.rpn_cloud_claim_graph(actor,session,workspace,'list','{}')->'edges') <> 1 then
        raise exception 'claim relationship did not persist';
    end if;
    gap_id := (public.rpn_scientific_records(actor,session,workspace,'save_gap',jsonb_build_object(
        'claim_id',claim_left,'citation_id',citation,'scope',jsonb_build_array(split_part(citation,'.',1)),
        'proposal',jsonb_build_object('basis','limitation','reported_wording','controlled trial',
            'source_quotation','The thermal experiment reports the exact baseline temperature for the controlled trial.')))->>'id')::uuid;
    if gap_id is null or public.rpn_scientific_records(other_actor,other_session,workspace,'list_gaps','{}') is not null
        or has_function_privilege('anon','public.rpn_scientific_records(uuid,uuid,uuid,text,jsonb)','execute')
        or jsonb_array_length(public.rpn_scientific_records(actor,session,workspace,'list_gaps','{}')) <> 1
        or public.rpn_scientific_records(actor,session,workspace,'review_gap',jsonb_build_object(
            'record_id',gap_id,'decision','needs_review','note','Check additional studies.')) is distinct from 'true'::jsonb then
        raise exception 'research gap scope, source, persistence or review failed';
    end if;
    if public.rpn_scientific_records(other_actor,other_session,workspace,'remove_gap',
        jsonb_build_object('record_id',gap_id)) is not null then
        raise exception 'foreign account removed a gap';
    end if;
    if not public.rpn_private_pdf_delete(actor,session,workspace,document) then
        raise exception 'indexed paper could not be deleted';
    end if;
    if public.rpn_bge_index_state(actor,session,workspace,array[document]) <> 0
        or jsonb_array_length(public.rpn_cloud_numerical_records(actor,session,workspace)) <> 0
        or jsonb_array_length(public.rpn_cloud_claim_graph(actor,session,workspace,'list','{}')->'claims') <> 0
        or jsonb_array_length(public.rpn_cloud_claim_graph(actor,session,workspace,'list','{}')->'edges') <> 0 then
        raise exception 'reindex or PDF erase cascade failed';
    end if;
    if jsonb_array_length(public.rpn_scientific_records(actor,session,workspace,'list_gaps','{}')) <> 0 then
        raise exception 'gap source deletion cascade failed';
    end if;
end $$;
rollback;
