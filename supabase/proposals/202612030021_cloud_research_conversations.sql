begin;
create table rpn_cloud.research_turns (
    workspace_id uuid not null references rpn_cloud.workspaces(id) on delete cascade,
    id uuid primary key default gen_random_uuid(),
    thread_id uuid not null,
    question text not null check (length(btrim(question)) between 1 and 300),
    answer text not null check (length(answer) <= 2000),
    citation_ids text[] not null check (cardinality(citation_ids) <= 8 and array_position(citation_ids,null) is null),
    created_at timestamptz not null default clock_timestamp()
);
create index research_turns_workspace on rpn_cloud.research_turns(workspace_id,created_at desc,id);
create index research_turns_sources on rpn_cloud.research_turns using gin(citation_ids);
alter table rpn_cloud.research_turns enable row level security;
alter table rpn_cloud.research_turns force row level security;
revoke all on rpn_cloud.research_turns from public,anon,authenticated,service_role;
grant select,insert,delete on rpn_cloud.research_turns to service_role;

create function rpn_cloud.erase_research_turns_for_passage()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
    delete from rpn_cloud.research_turns t
    where t.workspace_id = old.workspace_id and t.citation_ids @> array[old.id];
    return old;
end;
$$;
alter function rpn_cloud.erase_research_turns_for_passage() owner to postgres;
revoke all on function rpn_cloud.erase_research_turns_for_passage() from public,anon,authenticated,service_role;
create trigger erase_research_turns after delete on rpn_cloud.passages
for each row execute function rpn_cloud.erase_research_turns_for_passage();

create function public.rpn_cloud_research_history(actor_id uuid,actor_session uuid,corpus_id uuid)
returns table(id uuid, thread_id uuid, question text, answer text, citation_ids text[], created_at timestamptz)
language sql stable security invoker set search_path = '' as $$
    select t.id,t.thread_id,t.question,t.answer,t.citation_ids,t.created_at
    from rpn_cloud.research_turns t
    where t.workspace_id = corpus_id
        and rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        and exists(select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id)
    order by t.created_at desc,t.id desc limit 40;
$$;

create function public.rpn_cloud_save_research_turn(actor_id uuid,actor_session uuid,corpus_id uuid,
    parent_thread uuid,question_text text,answer_text text,sources text[])
returns uuid language plpgsql security definer set search_path = '' as $$
declare
    saved_thread uuid := coalesce(parent_thread,gen_random_uuid());
begin
    if not rpn_cloud.private_pdf_active_session(actor_id,actor_session)
        or not exists(select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id)
        or sources is null or cardinality(sources) > 8 or array_position(sources,null) is not null
        or (answer_text <> '' and cardinality(sources) = 0) then return null;
    end if;
    perform pg_advisory_xact_lock(726746903);
    if parent_thread is not null and not exists(select 1 from rpn_cloud.research_turns t
        where t.workspace_id = corpus_id and t.thread_id = parent_thread) then return null;
    end if;
    -- Keep cited rows alive until this transaction commits. A later source deletion erases this turn.
    perform 1 from rpn_cloud.passages p where p.workspace_id = corpus_id and p.id = any(sources)
        order by p.id for key share;
    if exists(select 1 from unnest(sources) s(id) where not exists(select 1 from rpn_cloud.passages p
        where p.workspace_id = corpus_id and p.id = s.id)) then return null;
    end if;
    delete from rpn_cloud.research_turns t where t.id in (
        select older.id from rpn_cloud.research_turns older where older.workspace_id = corpus_id
        order by older.created_at desc,older.id desc offset 39
    );
    if (select count(*) from rpn_cloud.research_turns) >= 8192 then return null; end if;
    insert into rpn_cloud.research_turns(workspace_id,thread_id,question,answer,citation_ids)
        values(corpus_id,saved_thread,question_text,answer_text,sources);
    return saved_thread;
end;
$$;

create function public.rpn_cloud_delete_research_thread(actor_id uuid,actor_session uuid,corpus_id uuid,target uuid)
returns boolean language sql volatile security invoker set search_path = '' as $$
    with removed as (
        delete from rpn_cloud.research_turns t where t.workspace_id = corpus_id and t.thread_id = target
          and rpn_cloud.private_pdf_active_session(actor_id,actor_session)
          and exists(select 1 from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id)
        returning 1
    ) select exists(select 1 from removed);
$$;
alter function public.rpn_cloud_save_research_turn(uuid,uuid,uuid,uuid,text,text,text[]) owner to postgres;
revoke all on function public.rpn_cloud_research_history(uuid,uuid,uuid),
  public.rpn_cloud_save_research_turn(uuid,uuid,uuid,uuid,text,text,text[]),
  public.rpn_cloud_delete_research_thread(uuid,uuid,uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function public.rpn_cloud_research_history(uuid,uuid,uuid),
  public.rpn_cloud_save_research_turn(uuid,uuid,uuid,uuid,text,text,text[]),
  public.rpn_cloud_delete_research_thread(uuid,uuid,uuid,uuid) to service_role;
commit;
