"""Аналитические запросы. Значения фильтров передаются отдельно от SQL."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from app.services.catalog import day, number

DURATION = "Средний срок ремонта по типам устройств"
OUTPUT = "Выработка мастеров"
FAULTS = "Частые неисправности по моделям"
REPEATS = "Повторные обращения в гарантийный период"
PARTS = "Расход запчастей"

ACCESS = {
    "sc_admin": (DURATION, OUTPUT, FAULTS, REPEATS, PARTS),
    "sc_receptionist": (DURATION, REPEATS),
    "sc_master": (OUTPUT, FAULTS),
    "sc_storekeeper": (PARTS,),
}

QUERIES = {
    DURATION: """
        SELECT t.name AS "Тип устройства", count(*) AS "Выдано",
               round(avg(extract(epoch FROM (o.issued_at - o.received_at))) / 86400, 2)
                   AS "Средний срок, дней"
        FROM repair_orders o
        JOIN devices d ON d.id = o.device_id
        JOIN device_models dm ON dm.id = d.model_id
        JOIN device_types t ON t.id = dm.device_type_id
        WHERE o.issued_at >= :start AND o.issued_at < :stop
          AND (SELECT st.name FROM status_history h
               JOIN order_statuses st ON st.id = h.status_id
               WHERE h.order_id = o.id
               ORDER BY h.changed_at DESC, h.id DESC LIMIT 1) = 'Выдан'
        GROUP BY t.id, t.name
        ORDER BY 3 DESC, t.name
    """,
    OUTPUT: """
        SELECT m.id AS "ID", m.full_name AS "Мастер",
               count(*) AS "Работ", sum(w.actual_cost) AS "Стоимость, ₽"
        FROM performed_works w
        JOIN masters m ON m.id = w.master_id
        WHERE w.finished_at >= :start AND w.finished_at < :stop
          AND (pg_has_role(session_user, 'sc_admin', 'USAGE') OR
               w.master_id = (SELECT master_id FROM app_users WHERE login = session_user))
        GROUP BY m.id, m.full_name
        ORDER BY 4 DESC, m.id
    """,
    FAULTS: """
        SELECT maker.name AS "Производитель", dm.name AS "Модель",
               f.name AS "Неисправность", count(DISTINCT o.id) AS "Заказов"
        FROM repair_orders o
        JOIN devices d ON d.id = o.device_id
        JOIN device_models dm ON dm.id = d.model_id
        JOIN manufacturers maker ON maker.id = dm.manufacturer_id
        JOIN order_faults ofa ON ofa.order_id = o.id
        JOIN faults f ON f.id = ofa.fault_id
        WHERE o.received_at >= :start AND o.received_at < :stop AND ofa.confirmed
        GROUP BY maker.name, dm.id, dm.name, f.id, f.name
        HAVING count(DISTINCT o.id) >= :minimum
        ORDER BY 4 DESC, maker.name, dm.name, f.name, dm.id
    """,
    REPEATS: """
        WITH matches AS (
            SELECT DISTINCT ON (r.id) r.id, r.received_at, r.order_number,
                   d.serial_number, prev.order_number AS original, w.number,
                   CASE WHEN r.source_warranty_id = w.id THEN 'Да' ELSE 'Нет' END AS accepted
            FROM repair_orders r
            JOIN devices d ON d.id = r.device_id
            JOIN repair_orders prev ON prev.device_id = r.device_id AND prev.id <> r.id
            JOIN warranties w ON w.order_id = prev.id
            WHERE r.received_at >= :start AND r.received_at < :stop
              AND prev.issued_at <= r.received_at
              AND CAST(r.received_at AS date) BETWEEN w.start_date AND w.end_date
            ORDER BY r.id, (r.source_warranty_id = w.id) DESC NULLS LAST,
                     prev.issued_at DESC, w.id DESC
        )
        SELECT order_number AS "Повторный заказ", received_at AS "Принят",
               serial_number AS "Серийный №", original AS "Первый заказ",
               number AS "Талон", accepted AS "По гарантии"
        FROM matches
        ORDER BY received_at DESC, id DESC
    """,
    PARTS: """
        SELECT p.sku AS "Артикул", p.name AS "Деталь",
               sum(u.quantity) AS "Количество, шт.",
               sum(u.quantity * u.unit_price) AS "Стоимость, ₽"
        FROM used_parts u
        JOIN parts p ON p.id = u.part_id
        WHERE u.used_at >= :start AND u.used_at < :stop
        GROUP BY p.id, p.sku, p.name
        ORDER BY 4 DESC, p.sku
    """,
}


@dataclass
class Report:
    title: str
    filters: str
    created: datetime
    author: str
    columns: list
    rows: list


def check_access(conn, title):
    login, role = conn.execute(text("""
        SELECT session_user, rolname FROM pg_catalog.pg_roles
        WHERE rolname IN ('sc_admin','sc_receptionist','sc_master','sc_storekeeper')
          AND pg_has_role(session_user, oid, 'USAGE')
    """)).one()
    if title not in ACCESS[role]:
        raise ValueError("Для вашей роли этот отчёт недоступен.")
    return login, role


def generate(engine, title, first, last, minimum):
    start, end = day(first.strip()), day(last.strip())
    if end < start or end.year == 9999:
        raise ValueError("Проверьте границы периода.")
    params = {"start": start, "stop": end + timedelta(days=1)}
    filters = f"С {start} по {end} включительно"
    if title == FAULTS:
        params["minimum"] = number(minimum.strip())
        filters += f" · минимум заказов: {params['minimum']}"
    with engine.connect() as conn:
        login, role = check_access(conn, title)
        if role == "sc_master":
            filters += " · только назначенные заказы"
        result = conn.execute(text(QUERIES[title]), params)
        columns = list(result.keys())
        rows = [tuple(row) for row in result]
    return Report(title, filters, datetime.now().replace(microsecond=0), login, columns, rows)
