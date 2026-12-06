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
    challenge_document uuid;
    challenge_citation text;
    run_id uuid;
    candidate_id uuid;
    comparison_id uuid;
    semantic_claim_id uuid;
    semantic_id uuid;
    plan_id uuid;
    literature_id uuid;
    literature_synthesis_id uuid;
    synthesis_id uuid;
    stress_id uuid;
    workflow_id uuid;
    scientific_report_id uuid;
    workflow_revision int := 0;
    workflow_stage text;
    workflow_artifact uuid;
    workflow_sources jsonb;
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
    comparison_id := (public.rpn_claim_comparisons(actor,session,workspace,'save_comparison',jsonb_build_object(
        'left_id',claim_left,'right_id',claim_right,'left_citation_id',citation,
        'right_citation_id',citation,'algorithm','context-v1',
        'result','{"relationship":"insufficient_evidence","limitation":"Literal context only."}'::jsonb))->>'id')::uuid;
    if comparison_id is null or public.rpn_claim_comparisons(other_actor,other_session,workspace,
        'list_comparisons','{}') is not null
        or has_function_privilege('authenticated','public.rpn_claim_comparisons(uuid,uuid,uuid,text,jsonb)','execute')
        or public.rpn_claim_comparisons(actor,session,workspace,'review_comparison',jsonb_build_object(
            'run_id',comparison_id,'decision','needs_review','note','Inspect full study context.')) is distinct from 'true'::jsonb
        or jsonb_array_length(public.rpn_claim_comparisons(actor,session,workspace,'list_comparisons','{}')) <> 1 then
        raise exception 'comparison persistence, review or isolation failed';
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
    challenge_document := public.rpn_private_pdf_put(actor,session,workspace,
        encode(convert_to('%PDF-1.4 independent replication','UTF8'),'base64'));
    perform public.rpn_publish_private_pdf_evidence(actor,session,workspace,challenge_document,
        jsonb_build_object('sha256',encode(sha256(convert_to('%PDF-1.4 independent replication','UTF8')),'hex'),
        'pages','[{"page":1,"size":[300,200]}]'::jsonb,
        'passages','[{"ordinal":1,"page":1,"quote":"The independent controlled trial reported a different baseline temperature.","bbox":[1,2,150,20],"kind":"text"}]'::jsonb));
    challenge_citation := public.rpn_bge_document_sources(actor,session,workspace,challenge_document) #>> '{sources,0,id}';
    semantic_claim_id := (public.rpn_cloud_claim_graph(actor,session,workspace,'save',jsonb_build_object(
        'citation_id',challenge_citation,'statement',
        'The independent controlled trial reported a different baseline temperature.',
        'context','{}'::jsonb))->>'id')::uuid;
    semantic_id := (public.rpn_semantic_comparisons(actor,session,workspace,'save_semantic',jsonb_build_object(
        'left_id',claim_left,'right_id',semantic_claim_id,'left_citation_id',citation,
        'right_citation_id',challenge_citation,'provider','groq','model','openai/gpt-oss-120b',
        'assessment','The sources differ in reported scope; substantive contradiction remains unverified.',
        'citation_ids',jsonb_build_array(citation,challenge_citation),
        'deterministic','{"relationship":"insufficient_evidence"}'::jsonb))->>'id')::uuid;
    if semantic_id is null
        or public.rpn_semantic_comparisons(other_actor,other_session,workspace,'list_semantic','{}') is not null
        or public.rpn_semantic_comparisons(actor,session,workspace,'review_semantic',jsonb_build_object(
            'run_id',semantic_id,'decision','needs_review','note','Inspect protocol differences.')) is distinct from 'true'::jsonb
        or jsonb_array_length(public.rpn_semantic_comparisons(actor,session,workspace,'list_semantic','{}')) <> 1
        or has_function_privilege('authenticated','public.rpn_semantic_comparisons(uuid,uuid,uuid,text,jsonb)','execute')
        then raise exception 'semantic comparison scope, persistence or reviewer isolation failed'; end if;
    -- The source gap was deliberately scoped to one paper, so a second-paper candidate must be rejected.
    if public.rpn_gap_challenges(actor,session,workspace,'challenge_gap',jsonb_build_object(
        'gap_id',gap_id,'query','"controlled" OR "trial"',
        'candidates',jsonb_build_array(jsonb_build_object('citation_id',challenge_citation,
            'matched_terms',jsonb_build_array('trial'))))) is not null then
        raise exception 'out-of-scope challenge citation accepted';
    end if;
    -- A separately scoped hypothesis can now persist an exact challenge and append-only verdict.
    gap_id := (public.rpn_scientific_records(actor,session,workspace,'save_gap',jsonb_build_object(
        'claim_id',claim_left,'citation_id',citation,
        'scope',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
        'proposal',jsonb_build_object('basis','limitation','reported_wording','controlled trial',
            'source_quotation','The thermal experiment reports the exact baseline temperature for the controlled trial.')))->>'id')::uuid;
    run_id := (public.rpn_gap_challenges(actor,session,workspace,'challenge_gap',jsonb_build_object(
        'gap_id',gap_id,'query','"controlled" OR "trial"',
        'candidates',jsonb_build_array(jsonb_build_object('citation_id',challenge_citation,
            'matched_terms',jsonb_build_array('trial')))))->>'id')::uuid;
    candidate_id := (public.rpn_gap_challenges(actor,session,workspace,'list_challenges','{}')
        #>> '{0,candidates,0,id}')::uuid;
    if run_id is null or candidate_id is null
        or public.rpn_gap_challenges(other_actor,other_session,workspace,'list_challenges','{}') is not null
        or public.rpn_gap_challenges(other_actor,other_session,workspace,'screen_gap',jsonb_build_object(
            'candidate_id',candidate_id,'verdict','not_relevant','note','Foreign review.')) is not null
        or has_function_privilege('authenticated','public.rpn_gap_challenges(uuid,uuid,uuid,text,jsonb)','execute')
        or public.rpn_gap_challenges(actor,session,workspace,'screen_gap',jsonb_build_object(
            'candidate_id',candidate_id,'verdict','requires_full_text_review','note','Check methods.')) is distinct from 'true'::jsonb
        or jsonb_array_length(public.rpn_gap_challenges(actor,session,workspace,'list_challenges','{}')
            #> '{0,candidates,0,screenings}') <> 1 then
        raise exception 'challenge persistence, screening, provenance or isolation failed';
    end if;
    synthesis_id := (public.rpn_synthesis_records(actor,session,workspace,'save_synthesis',jsonb_build_object(
        'scope',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
        'source_ids',jsonb_build_array(citation,challenge_citation),
        'payload',jsonb_build_object('scope',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
            'source_ids',jsonb_build_array(citation,challenge_citation),
            'rows',jsonb_build_array(jsonb_build_object('key','results')))))->>'id')::uuid;
    if synthesis_id is null or public.rpn_synthesis_records(other_actor,other_session,workspace,'list_syntheses','{}') is not null
        or public.rpn_synthesis_records(actor,session,workspace,'review_synthesis',jsonb_build_object(
            'run_id',synthesis_id,'decision','needs_review','note','Compare study protocols.')) is distinct from 'true'::jsonb
        or jsonb_array_length(public.rpn_synthesis_records(actor,session,workspace,'list_syntheses','{}')) <> 1
        or public.rpn_synthesis_records(actor,session,workspace,'list_syntheses','{}') #> '{0,source_ids}'
            <> jsonb_build_array(citation,challenge_citation)
        or has_function_privilege('authenticated','public.rpn_synthesis_records(uuid,uuid,uuid,text,jsonb)','execute') then
        raise exception 'synthesis scope, persistence or reviewer isolation failed';
    end if;
    stress_id := (public.rpn_stress_records(actor,session,workspace,'save_stress',jsonb_build_object(
        'claim_id',claim_left,'citation_id',citation,
        'scope',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
        'source_ids',jsonb_build_array(citation,challenge_citation),
        'payload',jsonb_build_object('conclusion','The thermal experiment reports the exact baseline temperature',
            'source_ids',jsonb_build_array(citation,challenge_citation))))->>'id')::uuid;
    if stress_id is null then raise exception 'stress save failed'; end if;
    if public.rpn_stress_records(other_actor,other_session,workspace,'list_stress','{}') is not null
        then raise exception 'stress foreign list allowed'; end if;
    if public.rpn_stress_records(actor,session,workspace,'review_stress',jsonb_build_object(
            'run_id',stress_id,'outcome','requires_further_investigation','note','Compare the independent methods.',
            'evidence_ids',jsonb_build_array(challenge_citation))) is distinct from 'true'::jsonb
        then raise exception 'stress owner review failed'; end if;
    if public.rpn_stress_records(actor,session,workspace,'review_stress',jsonb_build_object(
            'run_id',stress_id,'outcome','supported_within_reviewed_evidence','note','Invalid source.',
            'evidence_ids',jsonb_build_array('not-a-citation'))) is distinct from 'false'::jsonb
        then raise exception 'stress invalid evidence accepted'; end if;
    if has_function_privilege('authenticated','public.rpn_stress_records(uuid,uuid,uuid,text,jsonb)','execute') then
        raise exception 'stress scope, review evidence or direct access failed';
    end if;
    if public.rpn_scientific_records(actor,session,workspace,'review_gap',jsonb_build_object(
        'record_id',gap_id,'decision','approve_within_scope','note','Suitable for a proposed design.'))
        is distinct from 'true'::jsonb then raise exception 'gap plan origin review failed'; end if;
    plan_id := (public.rpn_experiment_plans(actor,session,workspace,'save_plan',jsonb_build_object(
        'gap_id',gap_id,'previous_id',null,
        'scope',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
        'source_ids',jsonb_build_array(citation,challenge_citation),
        'snapshot',jsonb_build_object('version','experiment-plan-v1',
            'paper_ids',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
            'source_ids',jsonb_build_array(citation,challenge_citation),
            'origin',jsonb_build_object('kind','reviewed_gap','gap_id',gap_id,'source_id',citation,
                'review_count',1),
            'fields',jsonb_build_object('question',jsonb_build_object('text','Can the method replicate?',
                'kind','researcher_authored')),
            'checklist',jsonb_build_array(jsonb_build_object('field','method','state','missing')),
            'premises',jsonb_build_array(
                jsonb_build_object('id',citation,'paper_id',split_part(citation,'.',1),'page',1,
                    'quote','The thermal experiment reports the exact baseline temperature for the controlled trial.'),
                jsonb_build_object('id',challenge_citation,'paper_id',split_part(challenge_citation,'.',1),
                    'page',1,'quote','The independent controlled trial reported a different baseline temperature.')))))
        ->>'id')::uuid;
    if plan_id is null or public.rpn_experiment_plans(other_actor,other_session,workspace,'list_plans','{}') is not null
        or public.rpn_experiment_plans(actor,session,workspace,'review_plan',jsonb_build_object(
            'plan_id',plan_id,'decision','changes_requested','note','Specify the evaluation method.'))
            is distinct from 'true'::jsonb
        or public.rpn_experiment_plans(actor,session,workspace,'review_plan',jsonb_build_object(
            'plan_id',plan_id,'decision','approve_design','note','Premature approval.'))
            is distinct from 'false'::jsonb
        or has_function_privilege('authenticated','public.rpn_experiment_plans(uuid,uuid,uuid,text,jsonb)','execute')
        then raise exception 'experiment plan persistence, review gate or owner isolation failed'; end if;
    literature_id := (public.rpn_literature_records(actor,session,workspace,'create_review',jsonb_build_object(
        'paper_ids',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
        'protocol',jsonb_build_object('title','Thermal baseline evidence','questions',jsonb_build_array(
            'Do independent trials report comparable baselines?'),'inclusion',jsonb_build_array('Controlled trial'),
            'exclusion',jsonb_build_array('No baseline reported'),
            'extraction_fields',jsonb_build_array('Methodology'))))->>'id')::uuid;
    if literature_id is null or public.rpn_literature_records(other_actor,other_session,workspace,
        'get_review',jsonb_build_object('review_id',literature_id)) is not null
        or public.rpn_literature_records(actor,session,workspace,'screen_paper',jsonb_build_object(
            'review_id',literature_id,'paper_id',split_part(citation,'.',1),'stage','full_text',
            'decision','included','reason','Exact full text reports the baseline.',
            'citation_id',citation)) is distinct from 'true'::jsonb
        or public.rpn_literature_records(actor,session,workspace,'extract_paper',jsonb_build_object(
            'review_id',literature_id,'paper_id',split_part(citation,'.',1),'field','Methodology',
            'state','reported','citation_id',citation,'quote','The thermal experiment reports',
            'quality','moderate','quality_note','Single controlled trial.')) is distinct from 'true'::jsonb
        or has_function_privilege('authenticated','public.rpn_literature_records(uuid,uuid,uuid,text,jsonb)','execute')
        then raise exception 'literature protocol, screening, extraction or owner scope failed'; end if;
    literature_synthesis_id := (public.rpn_literature_records(actor,session,workspace,
        'save_review_synthesis',jsonb_build_object('review_id',literature_id,
        'source_ids',jsonb_build_array(citation),
        'snapshot',jsonb_build_object('protocol_revision',1,'citation_ids',jsonb_build_array(citation),
            'limitations',jsonb_build_array('Selected papers only.'))))->>'id')::uuid;
    if literature_synthesis_id is null
        or jsonb_array_length(public.rpn_literature_records(actor,session,workspace,'get_review',
            jsonb_build_object('review_id',literature_id))->'syntheses')<>1
        then raise exception 'literature synthesis persistence failed'; end if;
    if public.rpn_research_workflows(actor,session,workspace,'create',jsonb_build_object(
        'definition',jsonb_build_object('version','research-workflow-v1','title','Invalid scope')))
        is not null then raise exception 'missing workflow paper scope accepted'; end if;
    workflow_id := (public.rpn_research_workflows(actor,session,workspace,'create',jsonb_build_object(
        'definition',jsonb_build_object('version','research-workflow-v1','title','Thermal research',
        'objective','Trace exact thermal evidence through design review.',
        'paper_ids',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)))))
        ->>'id')::uuid;
    if workflow_id is null or public.rpn_research_workflows(other_actor,other_session,workspace,
        'get',jsonb_build_object('workflow_id',workflow_id)) is not null
        or has_function_privilege('authenticated','public.rpn_research_workflows(uuid,uuid,uuid,text,jsonb)','execute')
        then raise exception 'workflow creation or isolation failed'; end if;
    if public.rpn_research_workflows(actor,session,workspace,'checkpoint',jsonb_build_object(
        'workflow_id',workflow_id,'stage','gap','artifact_id',gap_id,'source_ids',jsonb_build_array(citation),
        'expected_revision',0)) is not null then raise exception 'workflow dependency was bypassed'; end if;
    foreach workflow_stage in array array['claim','gap','challenge','synthesis','stress','experiment'] loop
        workflow_artifact := case workflow_stage when 'claim' then claim_left when 'gap' then gap_id
          when 'challenge' then run_id when 'synthesis' then synthesis_id when 'stress' then stress_id
          else plan_id end;
        workflow_sources := case workflow_stage when 'claim' then jsonb_build_array(citation)
          when 'gap' then jsonb_build_array(citation) when 'challenge' then jsonb_build_array(challenge_citation)
          else jsonb_build_array(citation,challenge_citation) end;
        if public.rpn_research_workflows(actor,session,workspace,'checkpoint',jsonb_build_object(
            'workflow_id',workflow_id,'stage',workflow_stage,'artifact_id',workflow_artifact,
            'source_ids',workflow_sources,'expected_revision',workflow_revision)) is null
            then raise exception 'workflow checkpoint failed: %',workflow_stage; end if;
        workflow_revision := workflow_revision+1;
        if public.rpn_research_workflows(actor,session,workspace,'decide',jsonb_build_object(
            'workflow_id',workflow_id,'stage',workflow_stage,'decision','approve',
            'note','Reviewed exact source evidence.','expected_revision',workflow_revision)) is null
            then raise exception 'workflow approval failed: %',workflow_stage; end if;
        workflow_revision := workflow_revision+1;
    end loop;
    if public.rpn_research_workflows(actor,session,workspace,'get',jsonb_build_object(
        'workflow_id',workflow_id))->>'status'<>'completed' then
        raise exception 'workflow did not complete'; end if;
    if public.rpn_scientific_reports(actor,session,workspace,'save',jsonb_build_object(
        'paper_ids',jsonb_build_array(split_part(citation,'.',1)),
        'inputs',jsonb_build_array(jsonb_build_object('kind','claim','id',claim_left)),
        'source_ids',jsonb_build_array(citation),
        'snapshot',jsonb_build_object('version','scientific-report-v1','paper_ids',
            jsonb_build_array(split_part(citation,'.',1)), 'source_ids',jsonb_build_array(citation))))
        is not null then raise exception 'missing report citation payload accepted'; end if;
    if public.rpn_scientific_reports(actor,session,workspace,'save',jsonb_build_object(
        'paper_ids',jsonb_build_array(split_part(citation,'.',1)),
        'inputs',jsonb_build_array(jsonb_build_object('kind','claim','id',claim_left)),
        'source_ids',jsonb_build_array(citation),
        'snapshot',jsonb_build_object('version','scientific-report-v1','paper_ids',
            jsonb_build_array(split_part(citation,'.',1)), 'source_ids',jsonb_build_array(citation),
            'citations',jsonb_build_array(jsonb_build_object('id',citation,
                'paper_id',split_part(citation,'.',1),'page',1,'quote','Invented quotation')))))
        is not null then raise exception 'invented report quotation accepted'; end if;
    scientific_report_id := (public.rpn_scientific_reports(actor,session,workspace,'save',jsonb_build_object(
        'paper_ids',jsonb_build_array(split_part(citation,'.',1),split_part(challenge_citation,'.',1)),
        'inputs',jsonb_build_array(jsonb_build_object('kind','workflow','id',workflow_id),
            jsonb_build_object('kind','synthesis','id',synthesis_id)),
        'source_ids',jsonb_build_array(citation,challenge_citation),
        'snapshot',jsonb_build_object('version','scientific-report-v1',
            'title','Thermal report','paper_ids',jsonb_build_array(split_part(citation,'.',1),
                split_part(challenge_citation,'.',1)),
            'source_ids',jsonb_build_array(citation,challenge_citation),
            'citations',jsonb_build_array(jsonb_build_object('id',citation,
                'paper_id',split_part(citation,'.',1),'page',1,
                'quote','The thermal experiment reports the exact baseline temperature for the controlled trial.'),
                jsonb_build_object('id',challenge_citation,'paper_id',split_part(challenge_citation,'.',1),
                'page',1,'quote','The independent controlled trial reported a different baseline temperature.')))))
        ->>'id')::uuid;
    if scientific_report_id is null
        or public.rpn_scientific_reports(other_actor,other_session,workspace,'get',
            jsonb_build_object('report_id',scientific_report_id)) is not null
        or has_function_privilege('authenticated','public.rpn_scientific_reports(uuid,uuid,uuid,text,jsonb)','execute')
        or public.rpn_scientific_reports(actor,session,workspace,'review',jsonb_build_object(
            'report_id',scientific_report_id,'decision','reviewed','note','Checked exact citations.'))
            is distinct from 'true'::jsonb then raise exception 'scientific report save, review or scope failed'; end if;
    if not public.rpn_private_pdf_delete(actor,session,workspace,document) then
        raise exception 'indexed paper could not be deleted';
    end if;
    if public.rpn_bge_index_state(actor,session,workspace,array[document]) <> 0
        or jsonb_array_length(public.rpn_cloud_numerical_records(actor,session,workspace)) <> 0
        or jsonb_array_length(public.rpn_cloud_claim_graph(actor,session,workspace,'list','{}')->'claims') <> 1
        or public.rpn_cloud_claim_graph(actor,session,workspace,'list','{}') #>> '{claims,0,id}' <> semantic_claim_id::text
        or jsonb_array_length(public.rpn_cloud_claim_graph(actor,session,workspace,'list','{}')->'edges') <> 0 then
        raise exception 'reindex or PDF erase cascade failed';
    end if;
    if jsonb_array_length(public.rpn_scientific_records(actor,session,workspace,'list_gaps','{}')) <> 0 then
        raise exception 'gap source deletion cascade failed';
    end if;
    if jsonb_array_length(public.rpn_gap_challenges(actor,session,workspace,'list_challenges','{}')) <> 0 then
        raise exception 'challenge source deletion cascade failed';
    end if;
    if jsonb_array_length(public.rpn_claim_comparisons(actor,session,workspace,'list_comparisons','{}')) <> 0 then
        raise exception 'comparison source deletion cascade failed';
    end if;
    if jsonb_array_length(public.rpn_synthesis_records(actor,session,workspace,'list_syntheses','{}')) <> 0 then
        raise exception 'synthesis source deletion cascade failed';
    end if;
    if jsonb_array_length(public.rpn_stress_records(actor,session,workspace,'list_stress','{}')) <> 0 then
        raise exception 'stress source deletion cascade failed';
    end if;
    if jsonb_array_length(public.rpn_semantic_comparisons(actor,session,workspace,'list_semantic','{}')) <> 0 then
        raise exception 'semantic assessment source deletion cascade failed';
    end if;
    if jsonb_array_length(public.rpn_experiment_plans(actor,session,workspace,'list_plans','{}')) <> 0 then
        raise exception 'experiment premise source deletion cascade failed';
    end if;
    if jsonb_array_length(public.rpn_literature_records(actor,session,workspace,'get_review',
        jsonb_build_object('review_id',literature_id))->'syntheses')<>0 then
        raise exception 'literature source deletion cascade failed';
    end if;
    if public.rpn_research_workflows(actor,session,workspace,'get',jsonb_build_object(
        'workflow_id',workflow_id)) is not null then
        raise exception 'workflow source deletion cascade failed';
    end if;
    if public.rpn_scientific_reports(actor,session,workspace,'get',jsonb_build_object(
        'report_id',scientific_report_id)) is not null then
        raise exception 'scientific report source deletion cascade failed';
    end if;
    if not public.rpn_private_pdf_delete(actor,session,workspace,challenge_document)
        or jsonb_array_length(public.rpn_cloud_claim_graph(actor,session,workspace,'list','{}')->'claims') <> 0 then
        raise exception 'remaining private paper deletion cascade failed';
    end if;
end $$;
reset role;
grant usage on schema auth to supabase_auth_admin;
grant select,delete on auth.users to supabase_auth_admin;
set local role supabase_auth_admin;
delete from auth.users where id='88888888-8888-4888-8888-888888888888';
reset role;
do $$
begin
    if exists(select 1 from auth.users where id='88888888-8888-4888-8888-888888888888')
       or exists(select 1 from auth.sessions where user_id='88888888-8888-4888-8888-888888888888')
       or exists(select 1 from rpn_cloud.workspaces where owner_id='88888888-8888-4888-8888-888888888888')
       or exists(select 1 from rpn_cloud.private_pdfs where workspace_id='dddddddd-dddd-4ddd-8ddd-dddddddddddd')
       or exists(select 1 from rpn_cloud.research_workflows where workspace_id='dddddddd-dddd-4ddd-8ddd-dddddddddddd')
       or exists(select 1 from rpn_cloud.scientific_reports where workspace_id='dddddddd-dddd-4ddd-8ddd-dddddddddddd')
       or exists(select 1 from rpn_cloud.literature_reviews where workspace_id='dddddddd-dddd-4ddd-8ddd-dddddddddddd')
       or not exists(select 1 from auth.users where id='77777777-7777-4777-8777-777777777777') then
        raise exception 'disposable account cascade or independent account preservation failed';
    end if;
end $$;
rollback;
