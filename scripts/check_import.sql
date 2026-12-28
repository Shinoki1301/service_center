-- Выполнить до и после импорта в service_center.
SELECT p.sku, p.name, s.quantity AS stock, s.updated_at
FROM public.parts AS p
JOIN public.part_stock AS s ON s.part_id = p.id
WHERE p.sku IN ('SC-0001-001-85', 'SC-0001-001-100', 'SC-0001-001-125')
ORDER BY p.id;
