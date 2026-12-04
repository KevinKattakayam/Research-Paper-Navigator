-- Candidate durable reservation ledger. No prompts, excerpts, API keys or answers are stored.
begin;
create table rpn_cloud.ai_reservations (
    id uuid primary key default gen_random_uuid(),
    actor_id uuid not null,
    reserved_units int not null check (reserved_units between 1 and 24000),
    reserved_at timestamptz not null default clock_timestamp()
);
alter table rpn_cloud.ai_reservations enable row level security;
alter table rpn_cloud.ai_reservations force row level security;
revoke all on rpn_cloud.ai_reservations from public, anon, authenticated, service_role;
grant select, insert, delete on rpn_cloud.ai_reservations to service_role;

create function public.rpn_reserve_cloud_ai(actor_id uuid, actor_session uuid, corpus_id uuid, units int)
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
    if exists (select 1 from rpn_cloud.ai_reservations r where r.reserved_at > instant - interval '60 seconds') then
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
revoke all on function public.rpn_reserve_cloud_ai(uuid,uuid,uuid,int)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_reserve_cloud_ai(uuid,uuid,uuid,int) to service_role;
commit;
