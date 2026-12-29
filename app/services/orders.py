"""Одна операция заказа выполняется в одной транзакции."""
from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import text, select, func, update
from app.database import models as m
from app.services.catalog import O, R, H, current_status, money, number, day
from app.services.business_logic import calculate_order_total, is_warranty_valid

DESK = "sc_receptionist"
MASTER = "sc_master"
NEW = "Принять"
EDIT = "Изменить"
CANCEL = "Отменить"
START = "Диагностика"
FAULT = "Неисправность"
QUOTE = "Оценить"
AGREE = "Согласовать"
WAIT = "Ждать детали"
REPAIR = "В ремонт"
RESERVE = "Резерв"
RELEASE = "Снять резерв"
USE = "Списать"
WORK = "Работа"
READY = "Готово"
ISSUE = "Выдать"
FORM = {
    NEW: {"device_id":"Устройство", "responsible_master_id":"Мастер", "problem_description":"Проблема",
          "planned":"План выдачи *", "warranty":"Гарантийный талон *"},
    EDIT: {"responsible_master_id":"Мастер", "problem_description":"Проблема", "planned":"План выдачи *"},
    FAULT: {"fault_id":"Неисправность", "note":"Диагностика"},
    QUOTE: {"cost":"Оценка, ₽"}, AGREE: {"cost":"Согласовано, ₽"},
    RESERVE: {"part_id":"Деталь","qty":"Количество"},
    RELEASE: {"reserve":"Активный резерв"},
    USE: {"reserve":"Активный резерв","price":"Цена за единицу, ₽"},
    WORK: {"service_id":"Работа", "cost":"Стоимость, ₽"},
    ISSUE: {"days":"Дней гарантии (0 без неё)", "terms":"Условия гарантии *"},
    CANCEL: {"reason":"Причина отмены"},
}


def actions(role, status):
    if status in ("Выдан","Отменён") or not status:
        return []
    if role == DESK:
        if status == "Принят":
            return [EDIT, CANCEL]
        if status == "Готов к выдаче":
            return [AGREE, ISSUE]
        if status in ("Ожидает согласования","Согласован","Ожидает запчастей","В ремонте"):
            return [AGREE, CANCEL]
        return [CANCEL]
    if role == MASTER:
        return {
            "Принят":[START],
            "Диагностика":[FAULT, QUOTE],
            "Согласован":[RESERVE, RELEASE, WAIT, REPAIR],
            "Ожидает запчастей":[RESERVE, RELEASE, REPAIR],
            "В ремонте":[FAULT, RESERVE, RELEASE, USE, WORK, READY],
        }.get(status, [])
    return []


def history(s, user, order, status, comment=None):
    status_id = s.scalar(select(m.OrderStatus.id).where(m.OrderStatus.name == status))
    s.add(H(order_id=order.id, status_id=status_id, changed_by=user.id, comment=comment))


def assign(s, order, data):
    master_id = s.scalar(text("SELECT id FROM public.available_masters WHERE id = :id"),
                         {"id": data["responsible_master_id"]})
    if master_id is None:
        raise ValueError("Мастер недоступен. Откройте форму заново и выберите другого мастера.")
    order.responsible_master_id = master_id
    order.problem_description = data["problem_description"]
    order.planned_issue_date = day(data["planned"]) if data["planned"] else None
    if order.planned_issue_date and order.planned_issue_date < (order.received_at.date() if order.received_at else date.today()):
        raise ValueError("Плановая дата раньше приёма.")


def create_order(s, user, data):
    if user.rolname != DESK:
        raise ValueError("Заказ оформляет приёмщик.")
    order = O(order_number="SC-" + uuid4().hex[:12].upper(), device_id=data["device_id"])
    assign(s, order, data)
    if data["warranty"]:
        w = s.scalar(select(m.Warranty).where(m.Warranty.number == data["warranty"]))
        if not w or s.get(O, w.order_id).device_id != order.device_id or not is_warranty_valid(s,w.id,date.today()):
            raise ValueError("Талон не найден, просрочен или относится к другому устройству.")
        order.source_warranty_id = w.id
    s.add(order)
    s.flush()
    history(s,user,order,"Принят")
    return order.id


def active(s, pk):
    return s.scalars(select(R).where(R.order_id==pk, R.status=="active").order_by(R.id)).all()


def apply_action(s, user, pk, action, data):
    if action == NEW:
        return create_order(s,user,data)
    order = s.get(O, pk, populate_existing=True, with_for_update=True)
    status = s.scalar(select(current_status()).select_from(O).where(O.id == pk))
    if not order or action not in actions(user.rolname, status):
        raise ValueError("Операция недоступна. Обновите список заказов.")
    if user.rolname == MASTER and user.master_id != order.responsible_master_id:
        raise ValueError("Заказ назначен другому мастеру.")
    now = s.scalar(select(func.now()))
    if action == EDIT:
        assign(s, order, data)
    elif action == START:
        history(s,user,order,"Диагностика")
    elif action == FAULT:
        s.merge(m.OrderFault(order_id=pk, fault_id=data["fault_id"], diagnosis_note=data["note"], confirmed=True))
    elif action == QUOTE:
        if not s.scalar(select(m.OrderFault.fault_id).where(m.OrderFault.order_id==pk, m.OrderFault.confirmed)):
            raise ValueError("Сначала укажите подтверждённую неисправность.")
        order.estimated_cost = money(data["cost"])
        history(s,user,order,"Ожидает согласования", f"Оценка {order.estimated_cost} ₽")
    elif action == AGREE:
        order.agreed_cost = money(data["cost"])
        order.agreed_at = now
        target = "Согласован" if status == "Ожидает согласования" else status
        history(s,user,order,target,f"Согласовано {order.agreed_cost} ₽")
    elif action == CANCEL:
        if s.scalar(select(m.UsedPart.id).where(m.UsedPart.order_id==pk)) or s.scalar(
                select(m.PerformedWork.id).where(m.PerformedWork.order_id==pk)):
            raise ValueError("Заказ с работами или списаниями отменить нельзя.")
        s.execute(update(R).where(R.order_id==pk, R.status=="active").values(status="cancelled"))
        order.issued_at = now
        history(s,user,order,"Отменён",data["reason"])
    elif action in (WAIT, REPAIR):
        history(s,user,order,"В ремонте" if action == REPAIR else "Ожидает запчастей")
    elif action == RESERVE:
        s.add(R(order_id=pk, part_id=data["part_id"], quantity=number(data["qty"])))
    elif action in (USE, RELEASE):
        r = s.get(R, data["reserve"], with_for_update=True)
        if not r or r.order_id != pk or r.status != "active":
            raise ValueError("Резерв уже закрыт.")
        if action == RELEASE:
            r.status = "cancelled"
        else:
            s.add(m.UsedPart(order_id=pk,part_id=r.part_id,quantity=r.quantity,unit_price=money(data["price"])))
    elif action == WORK:
        # Фиксируем уже выполненную работу в момент её регистрации.
        s.add(m.PerformedWork(order_id=pk, master_id=user.master_id, service_id=data["service_id"],
                              started_at=now, finished_at=now, actual_cost=money(data["cost"])))
    elif action == READY:
        if active(s,pk):
            raise ValueError("Спишите или снимите оставшиеся резервы.")
        if not s.scalar(select(m.PerformedWork.id).where(m.PerformedWork.order_id==pk, m.PerformedWork.finished_at.is_not(None))):
            raise ValueError("Добавьте выполненную работу.")
        if s.scalar(select(m.PerformedWork.id).where(m.PerformedWork.order_id==pk, m.PerformedWork.finished_at.is_(None))):
            raise ValueError("Есть незавершённые работы.")
        history(s,user,order,"Готов к выдаче")
    elif action == ISSUE:
        total = calculate_order_total(s, pk)
        if order.agreed_cost is None or total > order.agreed_cost:
            raise ValueError(f"Итог {total} ₽. Требуется повторное согласование.")
        if active(s,pk) or s.scalar(select(m.PerformedWork.id).where(
                m.PerformedWork.order_id==pk, m.PerformedWork.finished_at.is_(None))):
            raise ValueError("Не все работы или резервы закрыты.")
        order.issued_at = now
        days = number(data["days"],0,3650)
        if days:
            if not data["terms"]:
                raise ValueError("Заполните условия гарантии.")
            s.add(m.Warranty(number="WT-"+order.order_number, order_id=pk, start_date=now.date(),
                             end_date=now.date()+timedelta(days=days-1), terms=data["terms"]))
        history(s,user,order,"Выдан")
    return pk


def details(s, pk, role):
    order = s.get(O,pk)
    if order is None:
        raise ValueError("Заказ недоступен.")
    def price(value):
        return f"{value:,.2f} ₽".replace(",", " ").replace(".", ",")

    device = s.get(m.Device, order.device_id)
    status = s.scalar(select(current_status()).select_from(O).where(O.id == pk))
    master = s.get(m.Master, order.responsible_master_id) if order.responsible_master_id else None
    lines = [f"Заказ {order.order_number}   ·   {status}",
             f"Серийный номер — {device.serial_number}",
             f"Мастер — {master.full_name if master else 'не назначен'}",
             f"Проблема — {order.problem_description}", "",
             "Оценка — " + (price(order.estimated_cost) if order.estimated_cost is not None else "ещё не указана"),
             "Согласовано — " + (price(order.agreed_cost) if order.agreed_cost is not None else "нет согласованной суммы"),
             "Итого — " + price(calculate_order_total(s, pk))]
    if role != MASTER:
        client = s.get(m.Client,device.client_id)
        lines.append(f"Клиент — {client.full_name} · {client.phone}")
        if order.source_warranty_id:
            lines.append("Повтор по талону " + s.get(m.Warranty, order.source_warranty_id).number)
        w = s.scalar(select(m.Warranty).where(m.Warranty.order_id==pk))
        if w:
            lines.append(f"Талон {w.number} до {w.end_date} · {w.terms}")
    queries = {
        "История":select(H.changed_at,m.OrderStatus.name,H.changed_by,H.comment).join_from(H,m.OrderStatus)
            .where(H.order_id==pk).order_by(H.changed_at,H.id),
        "Диагностика":select(m.Fault.name,m.OrderFault.diagnosis_note).join_from(m.OrderFault,m.Fault)
            .where(m.OrderFault.order_id==pk),
        "Работы":select(m.Service.name,m.PerformedWork.actual_cost,m.PerformedWork.finished_at)
            .join_from(m.PerformedWork,m.Service).where(m.PerformedWork.order_id==pk),
        "Резервы":select(m.Part.name,R.quantity,R.status).join_from(R,m.Part).where(R.order_id==pk),
        "Списания":select(m.Part.name,m.UsedPart.quantity,m.UsedPart.unit_price)
            .join_from(m.UsedPart,m.Part).where(m.UsedPart.order_id==pk),
    }
    for title, q in queries.items():
        records = s.execute(q).all()
        if not records:
            continue
        lines.append("\n" + title)
        for row in records:
            values = list(row)
            if title == "История":
                values[0] = row[0].strftime("%d.%m.%Y %H:%M")
                values[2] = f"сотрудник № {row[2]}"
            elif title == "Диагностика" and row[0] == row[1]:
                values.pop()
            elif title == "Работы":
                values[1] = price(row[1])
            elif title == "Резервы":
                states = {"active": "в резерве", "used": "использован", "cancelled": "снят"}
                values[2] = states.get(row[2], row[2])
            elif title == "Списания":
                values[2] = price(row[2]) + " за шт."
            lines.append(" · ".join(str(x) for x in values if x is not None))
    return "\n".join(lines)
