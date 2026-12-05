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
    if public.rpn_groq_budget(actor,session,gen_random_uuid())->>'reason' <> 'workspace_unavailable' then
        raise exception 'foreign workspace accepted';
    end if;
    if not public.rpn_reserve_gemini_ai(actor,session,workspace,10000) then
        raise exception 'Gemini fixture reservation failed';
    end if;
    result := public.rpn_groq_budget(actor,session,workspace,4200);
    reservation := (result->>'reservation')::uuid;
    if reservation is null then raise exception 'Groq denied by Gemini or missing reservation'; end if;
    if public.rpn_groq_budget(actor,session,workspace,2000)->>'reason' <> 'request_in_progress' then
        raise exception 'duplicate in-flight request accepted';
    end if;
    if not public.rpn_settle_groq_budget(actor,session,workspace,reservation,100,200,120) then
        raise exception 'usage reconciliation failed';
    end if;
    if public.rpn_settle_groq_budget(actor,session,workspace,reservation,1,0,0) then
        raise exception 'duplicate settlement accepted';
    end if;
    result := public.rpn_groq_budget(actor,session,workspace,3000);
    if result->>'reason' <> 'rolling_minute_tokens' or result->>'retry_at' is null
        or (result->>'tokens_remaining')::int <> 31700 then
        raise exception 'daily reconciliation or conservative minute hold failed: %', result;
    end if;
    result := public.rpn_groq_budget(actor,session,workspace,2000);
    reservation := (result->>'reservation')::uuid;
    if reservation is null or not public.rpn_settle_groq_budget(actor,session,workspace,reservation,null,null,null) then
        raise exception 'unknown usage could not be settled conservatively';
    end if;
    result := public.rpn_groq_budget(actor,session,workspace);
    if result->>'reason' <> 'rolling_minute_requests' or (result->>'tokens_remaining')::int <> 29700 then
        raise exception 'unknown input should retain reservation: %', result;
    end if;
end $$;
reset role;
do $$
begin
    if has_function_privilege('authenticated','public.rpn_groq_budget(uuid,uuid,uuid,int)','execute')
        or has_function_privilege('anon','public.rpn_cloud_passage_context(uuid,text[],uuid[])','execute') then
        raise exception 'unexpected public budget or passage context grant';
    end if;
end $$;
rollback;
