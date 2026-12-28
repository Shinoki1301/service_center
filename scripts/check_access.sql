-- Запустить в service_center под sc_owner. Все проверки должны вернуть true.
SELECT current_database() = 'service_center' AS correct_db,
       (SELECT version_num FROM public.alembic_version) = '008' AS migration_ok,
       (SELECT count(*) FROM public.repair_orders) = 5000 AS demo_orders,
       (SELECT count(*) FROM public.app_users) = 23 AS employees,
       (SELECT count(*) FROM pg_catalog.pg_roles
        WHERE rolname IN ('admin_sc','receptionist','master_01','storekeeper')
          AND rolcanlogin AND NOT rolsuper AND NOT rolcreaterole AND NOT rolbypassrls) = 4 AS logins_ok,
       has_function_privilege('admin_sc','public.set_account_enabled(text,boolean)','EXECUTE') AS admin_can_lock,
       NOT has_function_privilege('master_01','public.set_account_enabled(text,boolean)','EXECUTE') AS master_cannot_lock,
       has_table_privilege('master_01','public.part_reservations','INSERT') AS master_can_reserve,
       NOT has_table_privilege('master_01','public.part_stock','UPDATE') AS master_cannot_edit_stock,
       has_table_privilege('storekeeper','public.part_stock','UPDATE') AS warehouse_can_edit_stock,
       NOT has_table_privilege('storekeeper','public.clients','SELECT') AS warehouse_no_clients,
       has_table_privilege('receptionist','public.clients','INSERT') AS desk_can_register;
