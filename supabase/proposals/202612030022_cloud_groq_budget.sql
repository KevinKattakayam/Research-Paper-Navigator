-- Provider-scoped reservations with conservative hold for any unknown usage.
begin;

alter table rpn_cloud.ai_reservations
    add column provider text check (provider in ('groq', 'gemini')),
    add column workspace_id uuid,
    add column settled_at timestamptz,
    add column input_tokens int,
    add column output_tokens int,
    add column reasoning_tokens int;
grant update (settled_at, input_tokens, output_tokens, reasoning_tokens) on rpn_cloud.ai_reservations to service_role;

create function public.rpn_groq_budget(actor_id uuid, actor_session uuid, corpus_id uuid, units int default null)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
    instant timestamptz;
    period_start timestamptz;
    period_end timestamptz;
    account_count int;
    workspace_count int;
    service_count int;
    account_tokens bigint;
    service_tokens bigint;
    minute_count int;
    minute_tokens bigint;
    pending_until timestamptz;
    retry_at timestamptz;
    reason text;
    reservation uuid;
    requested int := coalesce(units, 1536);
begin
    if not rpn_cloud.private_pdf_active_session(actor_id, actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id) then
        return jsonb_build_object('reason','workspace_unavailable');
    end if;
    if requested not between 1 and 5000 then
        return jsonb_build_object('reason','reservation_too_large');
    end if;

    perform pg_advisory_xact_lock(726746901);
    instant := clock_timestamp();
    period_start := date_trunc('day', instant, 'America/Los_Angeles');
    period_end := ((period_start at time zone 'America/Los_Angeles')::date + 1)::timestamp
        at time zone 'America/Los_Angeles';
    if units is not null then
        delete from rpn_cloud.ai_reservations r where r.reserved_at < period_start - interval '1 day';
    end if;

    select count(*), count(*) filter (where r.actor_id = rpn_groq_budget.actor_id),
        count(*) filter (where r.workspace_id = corpus_id),
        coalesce(sum(coalesce(r.input_tokens + r.output_tokens, r.reserved_units)),0),
        coalesce(sum(coalesce(r.input_tokens + r.output_tokens, r.reserved_units))
            filter (where r.actor_id = rpn_groq_budget.actor_id),0)
    into service_count, account_count, workspace_count, service_tokens, account_tokens
    from rpn_cloud.ai_reservations r where r.reserved_at >= period_start
        and (r.provider = 'groq' or r.provider is null);

    select count(*), coalesce(sum(r.reserved_units),0),
        max(r.reserved_at + interval '25 seconds') filter (where r.actor_id = rpn_groq_budget.actor_id
            and r.provider = 'groq' and r.settled_at is null and r.reserved_at > instant - interval '25 seconds')
    into minute_count, minute_tokens, pending_until
    from rpn_cloud.ai_reservations r where r.reserved_at > instant - interval '60 seconds'
        and (r.provider = 'groq' or r.provider is null);

    if account_count >= 16 then reason := 'account_daily_requests';
    elsif workspace_count >= 14 then reason := 'workspace_daily_requests';
    elsif service_count >= 48 then reason := 'service_daily_requests';
    elsif account_tokens + requested > 32000 then reason := 'account_daily_tokens';
    elsif service_tokens + requested > 90000 then reason := 'service_daily_tokens';
    elsif minute_count >= 2 or minute_tokens + requested > 7000 then
        reason := case when minute_count >= 2 then 'rolling_minute_requests' else 'rolling_minute_tokens' end;
        select min(expiry) into retry_at from (
            select r.reserved_at + interval '60 seconds' as expiry,
                count(*) over remaining as requests, sum(r.reserved_units) over remaining as tokens
            from rpn_cloud.ai_reservations r where r.reserved_at > instant - interval '60 seconds'
                and (r.provider = 'groq' or r.provider is null)
            window remaining as (order by r.reserved_at groups between 1 following and unbounded following)
        ) release where requests < 2 and coalesce(tokens,0) + requested <= 7000;
        retry_at := greatest(retry_at, pending_until);
    elsif pending_until is not null then
        reason := 'request_in_progress';
        retry_at := pending_until;
    end if;
    if reason is not null and retry_at is null then retry_at := period_end; end if;
    if reason is null and units is not null then
        insert into rpn_cloud.ai_reservations (actor_id, reserved_units, reserved_at, provider, workspace_id)
        values (actor_id, units, instant, 'groq', corpus_id) returning id into reservation;
        account_count := account_count + 1;
        workspace_count := workspace_count + 1;
        service_count := service_count + 1;
        account_tokens := account_tokens + units;
        service_tokens := service_tokens + units;
        minute_tokens := minute_tokens + units;
    end if;
    return jsonb_build_object('reason',reason,'retry_at',retry_at,'reset_at',period_end,
        'requests_remaining',greatest(0, least(16 - account_count,14 - workspace_count,48 - service_count)),
        'tokens_remaining',greatest(0, least(32000 - account_tokens,90000 - service_tokens)),
        'minute_tokens_remaining',greatest(0,7000 - minute_tokens),'reservation',reservation);
end;
$$;

create function public.rpn_settle_groq_budget(actor_id uuid, actor_session uuid, corpus_id uuid, reservation_id uuid,
    prompt_units int, completion_units int, reasoning_units int)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
    if not rpn_cloud.private_pdf_active_session(actor_id, actor_session)
        or not exists (select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id) then
        return false;
    end if;
    perform pg_advisory_xact_lock(726746901);
    update rpn_cloud.ai_reservations r set settled_at = clock_timestamp(),
        input_tokens = case when prompt_units between 1 and 24000 and completion_units between 0 and 24000
            then prompt_units end,
        output_tokens = case when prompt_units between 1 and 24000 and completion_units between 0 and 24000
            then completion_units end,
        reasoning_tokens = case when prompt_units between 1 and 24000 and completion_units between 0 and 24000
            and reasoning_units between 0 and completion_units then reasoning_units end
    where r.id = reservation_id and r.actor_id = rpn_settle_groq_budget.actor_id and r.workspace_id = corpus_id
        and r.provider = 'groq' and r.settled_at is null;
    return found;
end;
$$;

create function public.rpn_reserve_gemini_ai(actor_id uuid, actor_session uuid, corpus_id uuid, units int)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
    instant timestamptz;
    period_start timestamptz;
    account_count int;
    service_count int;
    account_tokens bigint;
    service_tokens bigint;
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
    if (select count(*) from rpn_cloud.ai_reservations r where r.reserved_at > instant - interval '60 seconds'
        and (r.provider = 'gemini' or r.provider is null)) >= 2 then
        return false;
    end if;
    select count(*), count(*) filter (where r.actor_id = rpn_reserve_gemini_ai.actor_id),
        coalesce(sum(r.reserved_units),0), coalesce(sum(r.reserved_units)
            filter (where r.actor_id = rpn_reserve_gemini_ai.actor_id),0)
    into service_count, account_count, service_tokens, account_tokens
    from rpn_cloud.ai_reservations r where r.reserved_at >= period_start
        and (r.provider = 'gemini' or r.provider is null);
    if service_count >= 12 or account_count >= 4 or service_tokens + units > 120000
        or account_tokens + units > 48000 then
        return false;
    end if;
    insert into rpn_cloud.ai_reservations (actor_id, reserved_units, reserved_at, provider, workspace_id)
    values (actor_id, units, instant, 'gemini', corpus_id);
    return true;
end;
$$;

revoke all on function public.rpn_groq_budget(uuid,uuid,uuid,int),
    public.rpn_settle_groq_budget(uuid,uuid,uuid,uuid,int,int,int),
    public.rpn_reserve_gemini_ai(uuid,uuid,uuid,int) from public, anon, authenticated, service_role;
grant execute on function public.rpn_groq_budget(uuid,uuid,uuid,int),
    public.rpn_settle_groq_budget(uuid,uuid,uuid,uuid,int,int,int),
    public.rpn_reserve_gemini_ai(uuid,uuid,uuid,int) to service_role;

create function public.rpn_cloud_passage_context(corpus_id uuid, anchors text[], source_ids uuid[])
returns table (id text, paper_id text, page int, bbox double precision[], section text,
    kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    select s.id, s.paper_id, s.page, s.bbox, s.section, s.kind, s.quote, p.provenance, p.private_document_id
    from unnest(anchors) with ordinality as a(id, rank)
    join rpn_cloud.passages h on h.workspace_id = corpus_id and h.id = a.id
    join rpn_cloud.papers p on p.workspace_id = h.workspace_id and p.id = h.paper_id
    join rpn_cloud.passages s on s.workspace_id = h.workspace_id and s.paper_id = h.paper_id and s.page = h.page
        and s.section is not distinct from h.section and s.kind = 'text'
        and s.ordinal in (h.ordinal - 1, h.ordinal + 1)
    where cardinality(anchors) between 1 and 3 and cardinality(source_ids) between 1 and 16
        and p.private_document_id = any(source_ids)
    order by a.rank, s.ordinal
    limit 6;
$$;
revoke all on function public.rpn_cloud_passage_context(uuid,text[],uuid[]) from public, anon, authenticated, service_role;
grant execute on function public.rpn_cloud_passage_context(uuid,text[],uuid[]) to authenticated;

notify pgrst, 'reload schema';
commit;
