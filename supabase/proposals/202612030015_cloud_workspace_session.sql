-- Let a signed-in user check only their own active session, without a backend service_role key.
begin;
create function public.rpn_current_workspace_session_active()
returns boolean language sql stable security definer set search_path = '' as $$
    select coalesce(
        auth.uid() is not null
        and auth.jwt()->>'is_anonymous' is distinct from 'true'
        and exists (
            select 1
            from auth.sessions s
            where s.user_id = auth.uid()
              and s.id = case
                when auth.jwt()->>'session_id' ~ '^[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}$'
                then (auth.jwt()->>'session_id')::uuid
              end
        ), false);
$$;
alter function public.rpn_current_workspace_session_active() owner to postgres;
revoke all on function public.rpn_current_workspace_session_active()
    from public, anon, authenticated, service_role;
grant execute on function public.rpn_current_workspace_session_active() to authenticated;
commit;
