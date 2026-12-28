-- Выполняйте в DataGrip для базы service_center. Все запросы только для чтения.
SELECT current_database(), current_user, version_num FROM public.alembic_version;

-- Первичный ремонт и повторное обращение. Сумма второго заказа равна нулю.
SELECT o.order_number, o.agreed_cost, public.calculate_order_total(o.id) AS total,
       w.number AS warranty_number,
       public.is_warranty_valid(w.id, o.received_at::date) AS valid_on_receipt
FROM public.repair_orders o
LEFT JOIN public.warranties w ON w.id = o.source_warranty_id
WHERE o.order_number IN ('SC-00001', 'SC-02501')
ORDER BY o.order_number;

-- Детали с активным резервом.
SELECT p.sku, p.name, s.quantity AS physical,
       sum(r.quantity) AS reserved,
       public.get_available_quantity(p.id) AS available
FROM public.parts p
JOIN public.part_stock s ON s.part_id = p.id
JOIN public.part_reservations r ON r.part_id = p.id
WHERE r.status = 'active'
GROUP BY p.id, s.quantity
ORDER BY p.sku
LIMIT 10;

-- Ожидается 0 расхождений в выданных согласованных заказах.
SELECT count(*) AS amount_errors
FROM public.repair_orders o
WHERE o.issued_at IS NOT NULL AND o.agreed_cost IS NOT NULL
  AND public.calculate_order_total(o.id) IS DISTINCT FROM o.agreed_cost;

-- Ожидается 0 отрицательных доступных остатков.
SELECT count(*) AS negative_available
FROM public.part_stock s
WHERE public.get_available_quantity(s.part_id) < 0;

-- Должно быть три триггера миграции 008.
SELECT tgname AS trigger_name, tgrelid::regclass AS table_name
FROM pg_trigger
WHERE NOT tgisinternal
  AND tgname IN ('check_part_reservation', 'update_part_stock', 'guard_stock')
ORDER BY tgname;
