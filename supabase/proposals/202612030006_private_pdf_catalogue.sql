-- Candidate for the same-origin authenticated workspace app.
begin;
create function public.rpn_private_pdf_list(actor_id uuid, actor_session uuid, corpus_id uuid)
returns jsonb language sql stable security invoker set search_path = '' as $$
    select coalesce((
        select jsonb_agg(p.id order by p.quota_slot)
        from rpn_cloud.private_pdfs p where p.workspace_id = w.id and p.deleted_at is null
    ), '[]'::jsonb)
    from rpn_cloud.workspaces w where w.id = corpus_id and w.owner_id = actor_id
        and rpn_cloud.private_pdf_active_session(actor_id, actor_session);
$$;
revoke all on function public.rpn_private_pdf_list(uuid,uuid,uuid)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_private_pdf_list(uuid,uuid,uuid) to service_role;

create function public.rpn_cloud_web_session_active(actor_id uuid, actor_session uuid)
returns boolean language sql stable security invoker set search_path = '' as $$
    select rpn_cloud.private_pdf_active_session(actor_id, actor_session);
$$;
revoke all on function public.rpn_cloud_web_session_active(uuid,uuid)
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_cloud_web_session_active(uuid,uuid) to service_role;
commit;
