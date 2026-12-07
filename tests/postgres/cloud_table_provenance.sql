\set ON_ERROR_STOP on
begin;
insert into auth.users(id) values ('88888888-8888-4888-8888-888888888888'),
                                  ('77777777-7777-4777-8777-777777777777');
insert into auth.sessions(id,user_id) values
    ('99999999-9999-4999-8999-999999999999','88888888-8888-4888-8888-888888888888'),
    ('66666666-6666-4666-8666-666666666666','77777777-7777-4777-8777-777777777777');
insert into rpn_cloud.workspaces(id,owner_id,slot,title)
values ('dddddddd-dddd-4ddd-8ddd-dddddddddddd','88888888-8888-4888-8888-888888888888',1,'Table fixture');
set local role service_role;
do $$
declare
    actor uuid := '88888888-8888-4888-8888-888888888888';
    session uuid := '99999999-9999-4999-8999-999999999999';
    workspace uuid := 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
    pdf bytea := convert_to('%PDF-1.4 table fixture','UTF8');
    document uuid;
    root_id text;
    cell_id text;
    other_cell_id text;
    caption_id text;
    heading_id text;
    other_heading_id text;
    row_id text;
    claim_id uuid;
    other_claim_id uuid;
    context_value jsonb;
    other_context jsonb;
begin
    document := public.rpn_private_pdf_put(actor,session,workspace,encode(pdf,'base64'));
    perform public.rpn_publish_private_pdf_evidence(actor,session,workspace,document,
        jsonb_build_object('sha256',encode(sha256(pdf),'hex'),'pages','[{"page":1,"size":[400,300]}]'::jsonb,
        'passages','[{"ordinal":1,"page":1,"quote":"We report Top-1 accuracy in Table 3 for CIFAR-10 evaluation.","bbox":[10,2,310,9],"kind":"text"},
                     {"ordinal":2,"page":1,"quote":"Table 3. CIFAR-10 test results","bbox":[10,10,300,22],"kind":"table_caption"},
                     {"ordinal":3,"page":1,"quote":"Top-1 accuracy","bbox":[184,35,240,46],"kind":"text"},
                     {"ordinal":4,"page":1,"quote":"ResNet-20 baseline","bbox":[20,70,145,82],"kind":"text"},
                     {"ordinal":5,"page":1,"quote":"91.19 ± 0.18","bbox":[192,70,232,82],"kind":"text"},
                     {"ordinal":6,"page":1,"quote":"99.71 ± 0.03","bbox":[280,70,320,82],"kind":"text"},
                     {"ordinal":7,"page":1,"quote":"Top-5 accuracy","bbox":[273,35,327,46],"kind":"text"}]'::jsonb));
    select id into root_id from rpn_cloud.passages where workspace_id=workspace and quote like 'We report%';
    select id into caption_id from rpn_cloud.passages where workspace_id=workspace and kind='table_caption';
    select id into heading_id from rpn_cloud.passages where workspace_id=workspace and quote='Top-1 accuracy';
    select id into other_heading_id from rpn_cloud.passages where workspace_id=workspace and quote='Top-5 accuracy';
    select id into row_id from rpn_cloud.passages where workspace_id=workspace and quote='ResNet-20 baseline';
    select id into cell_id from rpn_cloud.passages where workspace_id=workspace and quote like '91.19%';
    select id into other_cell_id from rpn_cloud.passages where workspace_id=workspace and quote like '99.71%';
    context_value := jsonb_build_object('dataset','CIFAR-10','metric','Top-1 accuracy',
        'numerical_result','91.19','_provenance',jsonb_build_object(
            'sources',jsonb_build_object('dataset',caption_id,'metric',heading_id,'numerical_result',cell_id),
            'table',jsonb_build_object('row_label',row_id,'column_heading',heading_id,
                                      'table_caption',caption_id)));
    claim_id := (public.rpn_cloud_claim_graph(actor,session,workspace,'save',jsonb_build_object(
        'citation_id',root_id,'statement','We report Top-1 accuracy in Table 3 for CIFAR-10 evaluation.',
        'context',context_value))->>'id')::uuid;
    other_context := jsonb_set(jsonb_set(context_value,'{numerical_result}','"99.71"'::jsonb),
                                '{_provenance,sources,numerical_result}',to_jsonb(other_cell_id));
    other_context := jsonb_set(jsonb_set(jsonb_set(other_context,'{metric}','"Top-5 accuracy"'::jsonb),
                                '{_provenance,sources,metric}',to_jsonb(other_heading_id)),
                                '{_provenance,table,column_heading}',to_jsonb(other_heading_id));
    other_claim_id := (public.rpn_cloud_claim_graph(actor,session,workspace,'save',jsonb_build_object(
        'citation_id',root_id,'statement','We report Top-1 accuracy in Table 3 for CIFAR-10 evaluation.',
        'context',other_context))->>'id')::uuid;
    if claim_id is null or public.rpn_cloud_claim_graph('77777777-7777-4777-8777-777777777777',
          '66666666-6666-4666-8666-666666666666',workspace,'list','{}') is not null
       or has_function_privilege('anon','public.rpn_cloud_claim_graph(uuid,uuid,uuid,text,jsonb)','execute') then
       raise exception 'linked claim save, scope or RPC grant failed';
    end if;
    if other_claim_id is null or other_claim_id=claim_id then
        raise exception 'distinct table results sharing a row were collapsed';
    end if;
    if has_function_privilege('anon','public.rpn_cloud_table_page(uuid,text,int)','execute')
       or has_function_privilege('anon','public.rpn_cloud_table_context(uuid,text)','execute')
       or (select count(*) from public.rpn_cloud_table_page(workspace,
           (select paper_id from rpn_cloud.passages where workspace_id=workspace and id=root_id),1)) <> 7 then
        raise exception 'table page scope or anonymous grant failed';
    end if;
    if (select count(*) from public.rpn_cloud_table_page('cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        (select paper_id from rpn_cloud.passages where workspace_id=workspace and id=root_id),1)) <> 0 then
        raise exception 'table page leaked across workspaces';
    end if;
end $$;
set local role authenticated;
select set_config('request.jwt.claim.sub','77777777-7777-4777-8777-777777777777',true);
do $$
begin
    if exists(select 1 from public.rpn_cloud_table_page('dddddddd-dddd-4ddd-8ddd-dddddddddddd',
            (select encode(sha256(convert_to('%PDF-1.4 table fixture','UTF8')),'hex')),1))
       or exists(select 1 from public.rpn_cloud_table_context('dddddddd-dddd-4ddd-8ddd-dddddddddddd',
            (select encode(sha256(convert_to('%PDF-1.4 table fixture','UTF8')),'hex')))) then
        raise exception 'another authenticated account read the table evidence';
    end if;
end $$;
select set_config('request.jwt.claim.sub','88888888-8888-4888-8888-888888888888',true);
do $$
begin
    if (select count(*) from public.rpn_cloud_table_page('dddddddd-dddd-4ddd-8ddd-dddddddddddd',
            encode(sha256(convert_to('%PDF-1.4 table fixture','UTF8')),'hex'),1)) <> 7 then
        raise exception 'owner could not read scoped table evidence';
    end if;
end $$;
reset role;
delete from rpn_cloud.passages where workspace_id='dddddddd-dddd-4ddd-8ddd-dddddddddddd'
    and quote like '91.19%';
set local role service_role;
do $$
begin
    if jsonb_array_length(public.rpn_cloud_claim_graph(
        '88888888-8888-4888-8888-888888888888',
        '99999999-9999-4999-8999-999999999999',
        'dddddddd-dddd-4ddd-8ddd-dddddddddddd','list','{}')->'claims') <> 1 then
        raise exception 'linked cell deletion did not preserve the independent result';
    end if;
end $$;
rollback;
