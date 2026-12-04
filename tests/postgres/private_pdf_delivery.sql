\set ON_ERROR_STOP on

insert into auth.users (id) values ('33333333-3333-4333-8333-333333333333'),
    ('11111111-1111-4111-8111-111111111111');
insert into auth.sessions (id, user_id)
values ('44444444-4444-4444-8444-444444444444', '33333333-3333-4333-8333-333333333333'),
       ('55555555-5555-4555-8555-555555555555', '11111111-1111-4111-8111-111111111111');
insert into rpn_cloud.workspaces (id, owner_id, slot, title)
values ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','33333333-3333-4333-8333-333333333333',1,'PDF pilot');

begin;
set local role service_role;
select public.rpn_private_pdf_put('33333333-3333-4333-8333-333333333333','44444444-4444-4444-8444-444444444444',
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','JVBERi1maXh0dXJl') as discarded \gset
rollback;

set role authenticated;
do $$
begin
    if has_function_privilege('public.rpn_private_pdf_read(uuid,uuid,uuid,uuid)', 'EXECUTE')
        or has_function_privilege('rpn_cloud.private_pdf_active_session(uuid,uuid)', 'EXECUTE')
        or has_function_privilege('public.rpn_private_pdf_list(uuid,uuid,uuid)', 'EXECUTE')
        or has_function_privilege('anon','public.rpn_private_pdf_read(uuid,uuid,uuid,uuid)', 'EXECUTE') then
        raise exception 'browser can call private PDF RPC';
    end if;
end $$;
reset role;

begin;
insert into storage.objects (bucket_id, name, owner_id) values (
    'rpn-staging-pdfs', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/slot-4.pdf',
    '33333333-3333-4333-8333-333333333333');
create policy simulated_broad_legacy_access on storage.objects for all to authenticated
    using (true) with check (true);
set local role authenticated;
do $$ begin
    if exists (select from storage.objects where bucket_id = 'rpn-staging-pdfs')
        then raise exception 'browser can bypass backend through Storage'; end if;
end $$;
rollback;

set role service_role;
do $$
declare
    owner_id uuid := '33333333-3333-4333-8333-333333333333';
    session_id uuid := '44444444-4444-4444-8444-444444444444';
    other_id uuid := '11111111-1111-4111-8111-111111111111';
    other_session uuid := '55555555-5555-4555-8555-555555555555';
    workspace uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    document uuid;
    next_document uuid;
begin
    if has_table_privilege('auth.sessions', 'SELECT') then
        raise exception 'backend received direct session table access';
    end if;
    if exists (select from rpn_cloud.private_pdfs where workspace_id = workspace) then
        raise exception 'rollback left a PDF behind';
    end if;
    document := public.rpn_private_pdf_put(owner_id, session_id, workspace, 'JVBERi1maXh0dXJl');
    if document is null or public.rpn_private_pdf_read(owner_id, session_id, workspace, document)
        is distinct from 'JVBERi1maXh0dXJl' then raise exception 'exact owner download failed'; end if;
    if public.rpn_private_pdf_list(owner_id, session_id, workspace) is distinct from jsonb_build_array(document)
        or public.rpn_private_pdf_list(other_id, other_session, workspace) is not null then
        raise exception 'PDF catalogue ownership failed';
    end if;
    if public.rpn_private_pdf_read(other_id, other_session, workspace, document) is not null
        or public.rpn_private_pdf_read(owner_id, other_session, workspace, document) is not null
        or public.rpn_private_pdf_delete(other_id, other_session, workspace, document) then
        raise exception 'ownership or session boundary failed';
    end if;
    begin
        perform public.rpn_private_pdf_delete(owner_id, session_id, workspace, document);
        raise exception 'simulate interrupted delete' using errcode = 'XX000';
    exception when sqlstate 'XX000' then
        if sqlerrm <> 'simulate interrupted delete' then raise; end if;
    end;
    if public.rpn_private_pdf_read(owner_id, session_id, workspace, document) is null
        then raise exception 'delete rollback lost the PDF'; end if;
    if not public.rpn_private_pdf_delete(owner_id, session_id, workspace, document) then
        raise exception 'initial deletion failed';
    end if;
    if not public.rpn_private_pdf_delete(owner_id, session_id, workspace, document) then
        raise exception 'repeated deletion failed';
    end if;
    if public.rpn_private_pdf_read(owner_id, session_id, workspace, document) is not null then
        raise exception 'read after deletion returned bytes';
    end if;
    if public.rpn_private_pdf_list(owner_id, session_id, workspace) is distinct from '[]'::jsonb then
        raise exception 'deleted PDF remained in the catalogue';
    end if;
    next_document := public.rpn_private_pdf_put(owner_id, session_id, workspace, 'JVBERi1maXh0dXJl');
    if next_document is null or next_document = document then raise exception 'document ID was reused'; end if;
end $$;
reset role;

delete from auth.sessions where user_id = '33333333-3333-4333-8333-333333333333';
set role service_role;
do $$
begin
    if exists (select from rpn_cloud.private_pdfs p
        where public.rpn_private_pdf_read('33333333-3333-4333-8333-333333333333',
          '44444444-4444-4444-8444-444444444444',p.workspace_id,p.id) is not null)
    then raise exception 'revoked session read a document'; end if;
end $$;
reset role;

delete from auth.users where id = '33333333-3333-4333-8333-333333333333';
do $$ begin
    if exists (select from rpn_cloud.private_pdfs) then raise exception 'account deletion left bytes'; end if;
end $$;
