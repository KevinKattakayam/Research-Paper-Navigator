\set ON_ERROR_STOP on
begin;
insert into rpn_cloud.papers(workspace_id,id,filename,parser_version,page_count,provenance)
values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',repeat('a',64),'fixture.pdf','100',1,'authored_fixture'),
       ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',repeat('b',64),'private.pdf','100',1,'server_verified');
insert into rpn_cloud.passages(workspace_id,paper_id,parser_version,page_count,ordinal,page,bbox,kind,quote)
select workspace_id,id,'100',1,1,1,array[1,1,10,10],'text','Exact source passage.'
from rpn_cloud.papers where workspace_id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    public_id text := repeat('a',64) || '.100.1';
    private_id text := repeat('b',64) || '.100.1';
    vector real[] := array[1::real] || array_fill(0::real,array[767]);
begin
    if not rpn_cloud.external_fixture_paper(
        'c40829bf4e9a76917a10de5289b4a08fd33d766743307abff2e93e35b8b4bf07', 'server_verified'
    ) or rpn_cloud.external_fixture_paper(
        'c40829bf4e9a76917a10de5289b4a08fd33d766743307abff2e93e35b8b4bf07', 'client_extracted'
    ) then
        raise exception 'only the verified fixture may be indexed for external processing';
    end if;
    if not public.rpn_store_fixture_vector(actor,session,workspace,public_id,vector) then
        raise exception 'approved fixture vector not stored';
    end if;
    if public.rpn_store_fixture_vector(actor,session,workspace,private_id,vector) then
        raise exception 'private evidence accepted external vector';
    end if;
    if (select array_agg(r.id) from public.rpn_search_fixture_vectors(actor,session,workspace,vector) r)
        is distinct from array[public_id] then
        raise exception 'source ID did not resolve through vector retrieval';
    end if;
    if exists (select 1 from public.rpn_search_fixture_vectors(actor,gen_random_uuid(),workspace,vector)) then
        raise exception 'invalid session received results';
    end if;
    delete from rpn_cloud.papers where workspace_id = workspace and id = repeat('a',64);
    if exists (select 1 from public.rpn_search_fixture_vectors(actor,session,workspace,vector)) then
        raise exception 'deleted citation retained a vector';
    end if;
end $$;
rollback;
