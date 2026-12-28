-- Однократная установка после 008 в отдельной БД проекта.
CREATE ROLE sc_admin NOLOGIN;
CREATE ROLE sc_receptionist NOLOGIN;
CREATE ROLE sc_master NOLOGIN;
CREATE ROLE sc_storekeeper NOLOGIN;
CREATE ROLE sc_lock_manager NOLOGIN CREATEROLE;
CREATE ROLE admin_sc LOGIN IN ROLE sc_admin;
CREATE ROLE receptionist LOGIN IN ROLE sc_receptionist;
CREATE ROLE master_01 LOGIN IN ROLE sc_master;
CREATE ROLE storekeeper LOGIN IN ROLE sc_storekeeper;
GRANT receptionist, master_01, storekeeper TO sc_lock_manager WITH ADMIN TRUE, INHERIT FALSE, SET FALSE;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO sc_admin, sc_receptionist, sc_master, sc_storekeeper;
GRANT SELECT ON app_users TO sc_admin, sc_receptionist, sc_master, sc_storekeeper;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO sc_admin;
GRANT INSERT, UPDATE, DELETE ON device_types, manufacturers, device_models, masters, faults, services TO sc_admin;
GRANT SELECT ON device_types, manufacturers, device_models, masters, order_statuses, faults, services, parts,
    repair_orders, status_history, order_faults, performed_works, part_reservations, used_parts TO sc_receptionist, sc_master;
GRANT SELECT, INSERT, UPDATE, DELETE ON clients, devices TO sc_receptionist;
GRANT INSERT ON repair_orders TO sc_receptionist;
GRANT UPDATE (device_id, responsible_master_id, planned_issue_date, issued_at, problem_description,
    agreed_cost, agreed_at, source_warranty_id) ON repair_orders TO sc_receptionist;
GRANT SELECT, INSERT, UPDATE ON warranties TO sc_receptionist;
GRANT INSERT ON status_history TO sc_receptionist, sc_master;
GRANT UPDATE (status) ON part_reservations TO sc_receptionist, sc_master;
GRANT SELECT ON devices, part_stock TO sc_master;
GRANT UPDATE (estimated_cost) ON repair_orders TO sc_master;
GRANT INSERT, UPDATE, DELETE ON order_faults, performed_works TO sc_master;
GRANT INSERT ON part_reservations, used_parts TO sc_master;
GRANT SELECT, INSERT, UPDATE, DELETE ON parts, part_stock TO sc_storekeeper;
GRANT SELECT ON part_reservations, used_parts TO sc_storekeeper;
GRANT USAGE ON SEQUENCE device_types_id_seq, manufacturers_id_seq, device_models_id_seq,
    masters_id_seq, faults_id_seq, services_id_seq TO sc_admin;
GRANT USAGE ON SEQUENCE clients_id_seq, devices_id_seq, repair_orders_id_seq, warranties_id_seq TO sc_receptionist;
GRANT USAGE ON SEQUENCE status_history_id_seq TO sc_receptionist, sc_master;
GRANT USAGE ON SEQUENCE performed_works_id_seq, part_reservations_id_seq, used_parts_id_seq TO sc_master;
GRANT USAGE ON SEQUENCE parts_id_seq TO sc_storekeeper;

-- Полный склад нужен триггерам даже при ограничении видимости заказов.
ALTER FUNCTION public.guard_stock() SECURITY DEFINER;
ALTER FUNCTION public.guard_stock() SET search_path = pg_catalog, pg_temp;
ALTER FUNCTION public.update_part_stock() SECURITY DEFINER;
ALTER FUNCTION public.update_part_stock() SET search_path = pg_catalog, pg_temp;
ALTER FUNCTION public.check_part_reservation() SECURITY DEFINER;
ALTER FUNCTION public.check_part_reservation() SET search_path = pg_catalog, pg_temp;
ALTER FUNCTION public.get_available_quantity(integer) SECURITY DEFINER;
ALTER FUNCTION public.get_available_quantity(integer) SET search_path = pg_catalog, pg_temp;
REVOKE EXECUTE ON FUNCTION public.guard_stock(), public.check_part_reservation(), public.update_part_stock(),
    public.calculate_order_total(integer), public.get_available_quantity(integer), public.is_warranty_valid(integer,date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.calculate_order_total(integer) TO sc_admin, sc_receptionist, sc_master;
GRANT EXECUTE ON FUNCTION public.get_available_quantity(integer) TO sc_admin, sc_master, sc_storekeeper;
GRANT EXECUTE ON FUNCTION public.is_warranty_valid(integer,date) TO sc_admin, sc_receptionist;

ALTER TABLE app_users ENABLE ROW LEVEL SECURITY;
CREATE POLICY self_account ON app_users FOR SELECT USING (login = session_user);
CREATE POLICY accounts ON app_users FOR SELECT TO sc_admin USING (true);
ALTER TABLE repair_orders ENABLE ROW LEVEL SECURITY;
CREATE POLICY desk ON repair_orders TO sc_admin, sc_receptionist USING (true);
CREATE POLICY assigned ON repair_orders TO sc_master
    USING (responsible_master_id = (SELECT master_id FROM public.app_users WHERE login = session_user));
ALTER TABLE devices ENABLE ROW LEVEL SECURITY;
CREATE POLICY desk ON devices TO sc_admin, sc_receptionist USING (true);
CREATE POLICY assigned ON devices FOR SELECT TO sc_master
    USING (id IN (SELECT device_id FROM public.repair_orders));

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['order_faults','performed_works','part_reservations','used_parts','status_history']
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY desk ON public.%I TO sc_admin, sc_receptionist USING (true)', t);
        EXECUTE format('CREATE POLICY assigned ON public.%I TO sc_master
            USING (order_id IN (SELECT id FROM public.repair_orders))', t);
    END LOOP;
END $$;
CREATE POLICY own_insert ON performed_works AS RESTRICTIVE FOR INSERT TO sc_master
    WITH CHECK (master_id = (SELECT master_id FROM public.app_users WHERE login = session_user));
CREATE POLICY own_update ON performed_works AS RESTRICTIVE FOR UPDATE TO sc_master
    USING (master_id = (SELECT master_id FROM public.app_users WHERE login = session_user));
CREATE POLICY own_delete ON performed_works AS RESTRICTIVE FOR DELETE TO sc_master
    USING (master_id = (SELECT master_id FROM public.app_users WHERE login = session_user));
CREATE POLICY author ON status_history AS RESTRICTIVE FOR INSERT TO sc_receptionist, sc_master
    WITH CHECK (changed_by = (SELECT id FROM public.app_users WHERE login = session_user));
CREATE POLICY warehouse ON part_reservations FOR SELECT TO sc_storekeeper USING (true);
CREATE POLICY warehouse ON used_parts FOR SELECT TO sc_storekeeper USING (true);

-- Ограниченный владелец функции может переключать LOGIN только для трёх сотрудников.
CREATE FUNCTION public.set_account_enabled(employee text, enabled boolean)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF employee IS NULL OR employee NOT IN ('receptionist','master_01','storekeeper') OR enabled IS NULL THEN
        RAISE EXCEPTION 'Недопустимая учётная запись';
    END IF;
    EXECUTE format('ALTER ROLE %I %s', employee, CASE WHEN enabled THEN 'LOGIN' ELSE 'NOLOGIN' END);
END $$;
ALTER FUNCTION public.set_account_enabled(text,boolean) OWNER TO sc_lock_manager;
REVOKE ALL ON FUNCTION public.set_account_enabled(text,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.set_account_enabled(text,boolean) TO sc_admin;
