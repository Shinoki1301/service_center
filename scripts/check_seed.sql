-- 1. Число записей во всех таблицах проекта.
SELECT 'app_users' AS table_name, count(*) AS rows_count FROM app_users
UNION ALL SELECT 'clients', count(*) FROM clients
UNION ALL SELECT 'device_models', count(*) FROM device_models
UNION ALL SELECT 'device_types', count(*) FROM device_types
UNION ALL SELECT 'devices', count(*) FROM devices
UNION ALL SELECT 'faults', count(*) FROM faults
UNION ALL SELECT 'manufacturers', count(*) FROM manufacturers
UNION ALL SELECT 'masters', count(*) FROM masters
UNION ALL SELECT 'order_faults', count(*) FROM order_faults
UNION ALL SELECT 'order_statuses', count(*) FROM order_statuses
UNION ALL SELECT 'part_reservations', count(*) FROM part_reservations
UNION ALL SELECT 'part_stock', count(*) FROM part_stock
UNION ALL SELECT 'parts', count(*) FROM parts
UNION ALL SELECT 'performed_works', count(*) FROM performed_works
UNION ALL SELECT 'repair_orders', count(*) FROM repair_orders
UNION ALL SELECT 'services', count(*) FROM services
UNION ALL SELECT 'status_history', count(*) FROM status_history
UNION ALL SELECT 'used_parts', count(*) FROM used_parts
UNION ALL SELECT 'warranties', count(*) FROM warranties
ORDER BY table_name;

-- 2. Текущий статус каждого заказа определяется последним событием.
WITH latest AS (
    SELECT DISTINCT ON (order_id) order_id, status_id
    FROM status_history
    ORDER BY order_id, changed_at DESC, id DESC
)
SELECT s.name, count(l.order_id) AS orders_count
FROM order_statuses s
LEFT JOIN latest l ON l.status_id = s.id
GROUP BY s.id, s.name
ORDER BY s.id;

-- 3. Все повторные обращения в срок действия предыдущего талона.
SELECT count(*) AS during_warranty,
       count(r.source_warranty_id) AS confirmed,
       count(*) FILTER (WHERE r.source_warranty_id IS NULL) AS other_fault
FROM repair_orders r
WHERE EXISTS (
    SELECT 1
    FROM warranties w
    JOIN repair_orders first_order ON first_order.id = w.order_id
    WHERE first_order.device_id = r.device_id
      AND first_order.id <> r.id
      AND first_order.issued_at <= r.received_at
      AND r.received_at::date BETWEEN w.start_date AND w.end_date
);

-- 4. Все значения должны быть равны нулю.
WITH reserved AS (
    SELECT part_id, sum(quantity) AS qty
    FROM part_reservations WHERE status = 'active' GROUP BY part_id
), labor AS (
    SELECT order_id, sum(actual_cost) AS total FROM performed_works GROUP BY order_id
), materials AS (
    SELECT order_id, sum(quantity * unit_price) AS total FROM used_parts GROUP BY order_id
)
SELECT
    (SELECT count(*) FROM repair_orders r WHERE NOT EXISTS (
        SELECT 1 FROM status_history h WHERE h.order_id = r.id
    )) AS no_history,
    (SELECT count(*) FROM parts p
     LEFT JOIN part_stock st ON st.part_id = p.id
     LEFT JOIN reserved res ON res.part_id = p.id
     WHERE st.part_id IS NULL OR st.quantity < coalesce(res.qty, 0)) AS stock_errors,
    (SELECT count(*) FROM repair_orders r
     JOIN warranties w ON w.id = r.source_warranty_id
     JOIN repair_orders prev ON prev.id = w.order_id
     WHERE r.device_id <> prev.device_id OR r.id = prev.id OR prev.issued_at > r.received_at
        OR r.received_at::date NOT BETWEEN w.start_date AND w.end_date) AS warranty_errors,
    (SELECT count(*) FROM repair_orders r
     LEFT JOIN labor l ON l.order_id = r.id
     LEFT JOIN materials p ON p.order_id = r.id
     WHERE r.issued_at IS NOT NULL AND r.agreed_cost IS NOT NULL
       AND r.agreed_cost <> coalesce(l.total, 0) + coalesce(p.total, 0)) AS cost_errors;

-- 5. Контрольная пара. Повторный заказ SC-02501 относится к SC-00001.
SELECT r.order_number, d.serial_number, r.received_at, r.agreed_cost,
       w.number AS presented_warranty, prev.order_number AS original_order
FROM repair_orders r
JOIN devices d ON d.id = r.device_id
LEFT JOIN warranties w ON w.id = r.source_warranty_id
LEFT JOIN repair_orders prev ON prev.id = w.order_id
WHERE r.order_number IN ('SC-00001', 'SC-02501')
ORDER BY r.received_at;
