-- Reconcile the rolling window from confirmed usage and preserve unresolved reservations.
begin;

create or replace function public.rpn_groq_budget(actor_id uuid, actor_session uuid, corpus_id uuid, units int default null)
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
    requested int := coalesce(units, 640);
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

    select count(*), coalesce(sum(case when r.provider = 'groq' and r.input_tokens is not null and r.output_tokens is not null
            then r.input_tokens + r.output_tokens + 192 else r.reserved_units end),0),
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
                count(*) over remaining as requests, sum(case when r.provider = 'groq' and r.input_tokens is not null and r.output_tokens is not null
            then r.input_tokens + r.output_tokens + 192 else r.reserved_units end) over remaining as tokens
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

create function public.rpn_cloud_novelty_evidence(corpus_id uuid, source_ids uuid[])
returns table (id text, paper_id text, page int, bbox double precision[], section text,
    kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    with scoped as (
        select s.id,s.paper_id,s.page,s.bbox,s.section,s.kind,s.quote,p.provenance,p.private_document_id,s.ordinal,
            case
                when s.quote ~* '\m(contributions?|novel|we propose|we introduce|we develop|we present)\M' then 1
                when s.quote ~* '\m(architecture|algorithm|pipeline|framework|mechanism|computes?|selects?)\M'
                     and coalesce(s.section,'') !~* 'related work' then 2
                when s.quote ~* '[0-9]' and s.quote ~* '\m(accuracy|latency|throughput|improvement|reduction|compared|performance|evaluation|error|speedup)\M' then 3
                when s.quote ~* '\m(limitations?|trade.off|future work|however)\M' then 4
            end as lane
        from rpn_cloud.passages s
        join rpn_cloud.papers p on p.workspace_id=s.workspace_id and p.id=s.paper_id
        where s.workspace_id=corpus_id and p.private_document_id=any(source_ids)
            and cardinality(source_ids) between 1 and 16 and s.kind='text'
            and coalesce(s.section,'') !~* 'references|bibliography|works cited'
    ), ranked as (
        select *, row_number() over (partition by lane order by
            case
                when lane=1 and coalesce(section,'') ~* 'abstract|introduction|contributions' then 0
                when lane=2 and coalesce(section,'') ~* 'method|architecture|design' then 0
                when lane=3 and coalesce(section,'') ~* 'result|evaluation|experiment' then 0
                when lane=4 and coalesce(section,'') ~* 'discussion|limitations|conclusion' then 0
                else 1 end, page, ordinal, id) as choice
        from scoped where lane is not null
    )
    select id,paper_id,page,bbox,section,kind,quote,provenance,private_document_id
    from ranked where choice <= 2 order by choice,lane limit 8;
$$;
revoke all on function public.rpn_cloud_novelty_evidence(uuid,uuid[]) from public, anon, authenticated, service_role;
grant execute on function public.rpn_cloud_novelty_evidence(uuid,uuid[]) to authenticated;

create or replace function public.rpn_cloud_passage_context(corpus_id uuid, anchors text[], source_ids uuid[])
returns table (id text, paper_id text, page int, bbox double precision[], section text,
    kind text, quote text, provenance text, document_id uuid)
language sql stable security invoker set search_path = '' as $$
    select s.id, s.paper_id, s.page, s.bbox, s.section, s.kind, s.quote, p.provenance, p.private_document_id
    from unnest(anchors) with ordinality as a(id, rank)
    join rpn_cloud.passages h on h.workspace_id = corpus_id and h.id = a.id
    join rpn_cloud.papers p on p.workspace_id = h.workspace_id and p.id = h.paper_id
    join rpn_cloud.passages s on s.workspace_id = h.workspace_id and s.paper_id = h.paper_id and s.page = h.page
        and s.section is not distinct from h.section and s.kind = 'text'
        and s.ordinal between h.ordinal - 2 and h.ordinal + 2 and s.ordinal <> h.ordinal
    where cardinality(anchors) between 1 and 3 and cardinality(source_ids) between 1 and 16
        and p.private_document_id = any(source_ids)
    order by a.rank,
        case when h.quote ~* '(contributions?|we propose|we introduce)' and s.ordinal > h.ordinal then 0 else 1 end,
        abs(s.ordinal - h.ordinal), s.ordinal
    limit 6;
$$;
notify pgrst, 'reload schema';
commit;
