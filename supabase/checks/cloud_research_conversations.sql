with target as (
    select to_regclass('rpn_cloud.research_turns') as relation,
           to_regprocedure('public.rpn_cloud_research_history(uuid,uuid,uuid)') as history_fn,
           to_regprocedure('public.rpn_cloud_save_research_turn(uuid,uuid,uuid,uuid,text,text,text[])') as save_fn,
           to_regprocedure('public.rpn_cloud_delete_research_thread(uuid,uuid,uuid,uuid)') as delete_fn
), rel as (
    select c.oid,c.relrowsecurity,c.relforcerowsecurity,c.reltuples,pg_total_relation_size(c.oid) as relation_bytes,
           pg_get_userbyid(c.relowner) as owner
    from target t join pg_class c on c.oid=t.relation
), funcs as (
    select t.history_fn,t.save_fn,t.delete_fn,
           (select count(*) from pg_trigger tr where tr.tgrelid='rpn_cloud.passages'::regclass and not tr.tgisinternal
             and tr.tgname='erase_research_turns') as passage_delete_trigger
    from target t
)
select pg_database_size(current_database()) as database_bytes,
       coalesce((select relation_bytes from rel),0) as conversation_storage_bytes,
       coalesce((select greatest(reltuples,0)::bigint from rel),0) as estimated_stored_turns,
       exists(select 1 from target where relation is not null) as table_present,
       coalesce((select relrowsecurity and relforcerowsecurity from rel),false) as forced_rls,
       coalesce((select owner='postgres' from rel),false) as owner_restricted,
       coalesce((select passage_delete_trigger=1 from funcs),false) as deletion_trigger,
       coalesce((select history_fn is not null and save_fn is not null and delete_fn is not null from funcs),false)
           as all_functions_present,
       coalesce((select
           not has_function_privilege('anon',history_fn,'EXECUTE')
           and not has_function_privilege('anon',save_fn,'EXECUTE')
           and not has_function_privilege('anon',delete_fn,'EXECUTE')
           and not has_function_privilege('authenticated',history_fn,'EXECUTE')
           and not has_function_privilege('authenticated',save_fn,'EXECUTE')
           and not has_function_privilege('authenticated',delete_fn,'EXECUTE')
           and has_function_privilege('service_role',history_fn,'EXECUTE')
           and has_function_privilege('service_role',save_fn,'EXECUTE')
           and has_function_privilege('service_role',delete_fn,'EXECUTE')
           from funcs where history_fn is not null and save_fn is not null and delete_fn is not null),false)
           as function_grants_restricted,
       coalesce((select
           not has_table_privilege('anon',relation,'SELECT, INSERT, UPDATE, DELETE')
           and not has_table_privilege('authenticated',relation,'SELECT, INSERT, UPDATE, DELETE')
           and has_table_privilege('service_role',relation,'SELECT, INSERT, DELETE')
           and not has_table_privilege('service_role',relation,'UPDATE')
           from target where relation is not null),false) as table_grants_restricted,
       to_regclass('rpn_cloud.workspaces') is not null
           and to_regclass('rpn_cloud.passages') is not null
           and to_regprocedure('rpn_cloud.private_pdf_active_session(uuid,uuid)') is not null
           as prerequisites_present,
       to_regprocedure('public.rpn_store_workspace_vector(uuid,uuid,uuid,text,real[],boolean)') is not null
           and to_regprocedure('public.rpn_search_workspace_vectors(uuid,uuid,uuid,real[],uuid[])') is not null
           as vector_migration_020_present;
