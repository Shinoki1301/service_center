"""Проверка этапа 6. Запуск из корня: uv run python -m scripts.check_logic"""

from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.database.connection import create_database_engine
from app.database.models import Part, PartReservation, PartStock, RepairOrder, UsedPart, Warranty
from app.services.business_logic import (
    calculate_order_total, get_available_quantity, is_warranty_valid
)


def check(condition, message):
    if not condition:
        raise ValueError(message)
    print("OK:", message)


def check_functions(session):
    first = session.scalar(select(RepairOrder).where(RepairOrder.order_number == "SC-00001"))
    repeat = session.scalar(select(RepairOrder).where(RepairOrder.order_number == "SC-02501"))
    if first is None or repeat is None:
        raise ValueError("Нет контрольных заказов из набора этапа 5.")
    ticket = session.get(Warranty, repeat.source_warranty_id)
    if ticket is None or ticket.order_id != first.id:
        raise ValueError("Проверьте связь повторного заказа с талоном.")

    total = calculate_order_total(session, first.id)
    print(f"{first.order_number}: {total} руб.")
    check(total == first.agreed_cost, "Итог равен согласованной сумме первого заказа")
    check(calculate_order_total(session, repeat.id) == 0, "Гарантийный ремонт бесплатный")
    check(is_warranty_valid(session, ticket.id, repeat.received_at.date()), "Талон действовал при обращении")
    check(is_warranty_valid(session, ticket.id, ticket.end_date), "Последний день входит в срок")
    check(not is_warranty_valid(session, ticket.id, ticket.end_date + timedelta(days=1)),
          "После окончания гарантии возвращается False")


def expect_error(session, row, message):
    # SAVEPOINT откатывает только ожидаемо неудачный запрос.
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except DBAPIError as error:
        if error.orig.pgcode != "P0001" or message not in str(error.orig):
            raise
        print("OK: PostgreSQL отклонил операцию —", message)
    else:
        raise ValueError("Ожидался отказ: " + message)


def check_stock(session):
    order_id = session.scalar(
        select(RepairOrder.id)
        .where(RepairOrder.agreed_at.is_not(None), RepairOrder.issued_at.is_(None))
        .order_by(RepairOrder.id).limit(1)
    )
    if order_id is None:
        raise ValueError("Для проверки нужен открытый согласованный заказ.")
    part = Part(sku="DEMO-008-TEST", name="Контрольный разъём", purchase_price=350)
    session.add(part)
    session.flush()
    session.add(PartStock(part_id=part.id, quantity=3))
    session.flush()
    key = dict(order_id=order_id, part_id=part.id)
    before = calculate_order_total(session, order_id)

    reserve = PartReservation(**key, quantity=1)
    session.add(reserve)
    session.flush()
    check(get_available_quantity(session, part.id) == 2, "После резерва доступно 2 из 3")
    expect_error(session, PartReservation(**key, quantity=3), "Недостаточно свободных запчастей")

    session.add(UsedPart(**key, quantity=1, unit_price=500))
    session.flush()
    session.refresh(reserve)
    physical = session.scalar(select(PartStock.quantity).where(PartStock.part_id == part.id))
    check(reserve.status == "used" and physical == 2, "Резерв закрыт, физический остаток 2")
    check(get_available_quantity(session, part.id) == 2, "Деталь не вычитается второй раз")
    check(calculate_order_total(session, order_id) == before + 500, "Стоимость выросла на 500 руб.")
    expect_error(session, UsedPart(**key, quantity=1, unit_price=500), "Нужен один активный резерв")

    cancelled = PartReservation(**key, quantity=1)
    session.add(cancelled)
    session.flush()
    cancelled.status = "cancelled"
    session.flush()
    check(get_available_quantity(session, part.id) == 2, "При отмене резерв освобождён")


def main():
    engine = create_database_engine()
    try:
        with Session(engine) as session:
            if session.scalar(text("SELECT current_database()")) != "service_center":
                raise ValueError("Проверьте базу в .env.")
            check_functions(session)
            check_stock(session)
            session.rollback()
            print("Проверка завершена. Тестовые изменения отменены.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
