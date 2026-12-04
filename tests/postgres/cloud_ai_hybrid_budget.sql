\set ON_ERROR_STOP on
begin;
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
begin
    if not public.rpn_reserve_cloud_ai(actor,session,workspace,1500) then
        raise exception 'embedding reservation failed';
    end if;
    if not public.rpn_reserve_cloud_ai(actor,session,workspace,8000) then
        raise exception 'answer reservation failed';
    end if;
    if public.rpn_reserve_cloud_ai(actor,session,workspace,1000) then
        raise exception 'third operation bypassed global rolling limit';
    end if;
end $$;
rollback;
