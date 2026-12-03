\set ON_ERROR_STOP on
begin;
insert into auth.users(id) values ('66666666-6666-4666-8666-666666666666');
insert into auth.sessions(id,user_id) values ('77777777-7777-4777-8777-777777777777','66666666-6666-4666-8666-666666666666');
insert into rpn_cloud.workspaces (id, owner_id, slot, title)
values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','66666666-6666-4666-8666-666666666666',1,'First workspace'),
       ('cccccccc-cccc-4ccc-8ccc-cccccccccccc','66666666-6666-4666-8666-666666666666',2,'Second workspace');

set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    first_workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    second_workspace uuid := 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
    first_document uuid;
begin
    first_document := public.rpn_private_pdf_put(actor, session, first_workspace, 'JVBERi1maXh0dXJl');
    perform public.rpn_private_pdf_put(actor, session, second_workspace, 'JVBERi1maXh0dXJl');
    begin
        perform public.rpn_private_pdf_put(actor, session, second_workspace, 'JVBERi1maXh0dXJl');
        raise exception 'account quota was not enforced' using errcode = 'XX000';
    exception when raise_exception then
        if sqlerrm <> 'Account PDF quota reached.' then raise; end if;
    end;
    if public.rpn_private_pdf_delete(actor, session, first_workspace, first_document) is not true then
        raise exception 'account could not release its slot';
    end if;
    if public.rpn_private_pdf_put(actor, session, second_workspace, 'JVBERi1maXh0dXJl') is null then
        raise exception 'released slot was unavailable';
    end if;
end $$;
rollback;
