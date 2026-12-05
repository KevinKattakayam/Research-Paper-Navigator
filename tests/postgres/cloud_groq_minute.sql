\set ON_ERROR_STOP on
begin;
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    result jsonb;
    reservation uuid;
begin
    result := public.rpn_groq_budget(actor,session,workspace,3746);
    reservation := (result->>'reservation')::uuid;
    if reservation is null or not public.rpn_settle_groq_budget(actor,session,workspace,reservation,582,272,35) then
        raise exception 'fixture could not record reported usage';
    end if;
    result := public.rpn_groq_budget(actor,session,workspace,4500);
    if result->>'reservation' is null or (result->>'minute_tokens_remaining')::int <> 1454 then
        raise exception 'settled usage did not leave room for the next request';
    end if;
    result := public.rpn_groq_budget(actor,session,workspace,1000);
    if result->>'reason' <> 'rolling_minute_requests' or (result->>'retry_at')::timestamptz <= clock_timestamp() then
        raise exception 'rolling request guard or retry calculation regressed';
    end if;
end $$;
rollback;
