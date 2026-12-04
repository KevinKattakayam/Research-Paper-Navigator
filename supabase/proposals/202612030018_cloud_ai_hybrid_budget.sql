-- A hybrid turn may reserve one embedding and one answer under the same global budget.
begin;

create or replace function public.rpn_reserve_cloud_ai(actor_id uuid, actor_session uuid, corpus_id uuid, units int)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
    instant timestamptz;
    period_start timestamptz;
    account_requests int;
    global_requests int;
    account_units bigint;
    global_units bigint;
begin
    if units is null or units not between 1 and 24000
        or not rpn_cloud.private_pdf_active_session(actor_id, actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id) then
        return false;
    end if;
    perform pg_advisory_xact_lock(726746901);
    instant := clock_timestamp();
    period_start := date_trunc('day', instant, 'America/Los_Angeles');
    delete from rpn_cloud.ai_reservations r where r.reserved_at < period_start - interval '1 day';
    if (select count(*) from rpn_cloud.ai_reservations r
        where r.reserved_at > instant - interval '60 seconds') >= 2 then
        return false;
    end if;
    select count(*), coalesce(sum(r.reserved_units),0),
        count(*) filter (where r.actor_id = rpn_reserve_cloud_ai.actor_id),
        coalesce(sum(r.reserved_units) filter (where r.actor_id = rpn_reserve_cloud_ai.actor_id),0)
    into global_requests, global_units, account_requests, account_units
    from rpn_cloud.ai_reservations r where r.reserved_at >= period_start;
    if global_requests >= 12 or account_requests >= 4 or global_units + units > 120000
        or account_units + units > 48000 then
        return false;
    end if;
    insert into rpn_cloud.ai_reservations (actor_id,reserved_units,reserved_at) values (actor_id,units,instant);
    return true;
end;
$$;

commit;
