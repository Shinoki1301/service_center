-- Дополнительные роли создаются без паролей и входа, в том числе при тестовом восстановлении.
DO $$
DECLARE
    employee text;
BEGIN
    FOR i IN 2..20 LOOP
        employee := 'master_' || lpad(i::text, 2, '0');
        EXECUTE format('CREATE ROLE %I NOLOGIN IN ROLE sc_master', employee);
        EXECUTE format('GRANT %I TO sc_lock_manager WITH ADMIN TRUE, INHERIT FALSE, SET FALSE', employee);
    END LOOP;
END $$;

-- Объекты базы
CREATE OR REPLACE FUNCTION public.set_account_enabled(employee text, enabled boolean)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF employee IS NULL OR enabled IS NULL OR
       (employee NOT IN ('receptionist','storekeeper') AND employee !~ '^master_(0[1-9]|1[0-9]|20)$') THEN
        RAISE EXCEPTION 'Недопустимая учётная запись';
    END IF;
    EXECUTE format('ALTER ROLE %I %s', employee, CASE WHEN enabled THEN 'LOGIN' ELSE 'NOLOGIN' END);
END $$;
ALTER FUNCTION public.set_account_enabled(text,boolean) OWNER TO sc_lock_manager;
REVOKE ALL ON FUNCTION public.set_account_enabled(text,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.set_account_enabled(text,boolean) TO sc_admin;

-- Приёмщику нужны только доступные мастера, а не все строки app_users.
CREATE VIEW public.available_masters AS
SELECT m.id, m.full_name, u.login
FROM public.masters m
JOIN public.app_users u ON u.master_id = m.id
JOIN pg_catalog.pg_roles r ON r.rolname = u.login
WHERE m.is_active AND r.rolcanlogin AND pg_has_role(r.oid, 'sc_master', 'USAGE')
  AND u.login ~ '^master_(0[1-9]|1[0-9]|20)$';
ALTER VIEW public.available_masters OWNER TO sc_owner;
REVOKE ALL ON public.available_masters FROM PUBLIC;
GRANT SELECT ON public.available_masters TO sc_receptionist, sc_admin;
