\set ON_ERROR_STOP on
begin;
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
begin
    if public.rpn_reserve_cloud_ai(actor,session,gen_random_uuid(),1000) then
        raise exception 'unowned workspace got a reservation';
    end if;
    if public.rpn_reserve_cloud_ai(actor,gen_random_uuid(),workspace,1000) then
        raise exception 'invalid session got a reservation';
    end if;
    if not public.rpn_reserve_cloud_ai(actor,session,workspace,24000) then
        raise exception 'first reservation failed';
    end if;
    if public.rpn_reserve_cloud_ai(actor,session,workspace,24000) then
        raise exception 'global burst limit failed';
    end if;
end $$;
reset role;
update rpn_cloud.ai_reservations set reserved_at = now() - interval '2 minutes';
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
begin
    if not public.rpn_reserve_cloud_ai(actor,session,workspace,24000) then
        raise exception 'second reservation failed';
    end if;
end $$;
reset role;
-- Pin both reservations to today while aging them beyond the burst window when possible.
update rpn_cloud.ai_reservations set reserved_at = greatest(
    date_trunc('day', now(), 'America/Los_Angeles'), now() - interval '2 minutes');
set local role service_role;
do $$ begin
    if public.rpn_reserve_cloud_ai('66666666-6666-4666-8666-666666666666',
        '77777777-7777-4777-8777-777777777777','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',1) then
        raise exception 'account budget was exceeded';
    end if;
end $$;
rollback;
