"""Списки, справочники и проверка полей."""
from datetime import date
from decimal import Decimal, InvalidOperation
import re

from sqlalchemy import text, select, func, or_, String, cast
from app.database import models as m
from app.services.business_logic import get_available_quantity

PAGE = 25
O = m.RepairOrder
H = m.StatusHistory
R = m.PartReservation

SECTIONS = {
    "sc_admin": [m.DeviceType, m.Manufacturer, m.DeviceModel, m.Master, m.Fault, m.Service, O],
    "sc_receptionist": [O, m.Client, m.Device, m.Warranty],
    "sc_master": [O],
    "sc_storekeeper": [m.Part, R, m.UsedPart],
}
TITLES = {
    m.Client: "Клиенты", m.Device: "Устройства", O: "Заказы", m.Warranty: "Гарантии",
    m.DeviceType: "Типы техники", m.Manufacturer: "Производители", m.DeviceModel: "Модели",
    m.Master: "Мастера", m.Fault: "Неисправности", m.Service: "Прейскурант",
    m.Part: "Склад", R: "Резервы", m.UsedPart: "Расход деталей",
}
FIELDS = {
    m.Client: {"full_name":"ФИО", "phone":"Телефон", "email":"Почта"},
    m.Device: {"serial_number":"Серийный номер", "client_id":"Клиент", "model_id":"Модель",
               "purchase_date":"Дата покупки"},
    m.Master: {"full_name":"ФИО", "phone":"Телефон", "hired_on":"Дата приёма",
               "specialization":"Специализация", "is_active":"Активен"},
    m.DeviceType: {"name":"Название", "description":"Описание"},
    m.Manufacturer: {"name":"Название", "country":"Страна"},
    m.DeviceModel: {"name":"Модель", "manufacturer_id":"Производитель", "device_type_id":"Тип"},
    m.Fault: {"name":"Название", "description":"Описание"},
    m.Service: {"name":"Работа", "base_price":"Цена, ₽", "standard_minutes":"Минуты", "description":"Описание"},
    m.Part: {"sku":"Артикул", "name":"Деталь", "purchase_price":"Закупка, ₽",
             "description":"Описание", "quantity":"На складе"},
}


def money(value):
    try:
        if not re.fullmatch(r"[0-9]+([.,][0-9]{1,2})?", value):
            raise ValueError
        n = Decimal(value.replace(",", "."))
        if not n.is_finite() or not 0 <= n < 10**10 or n != n.quantize(Decimal("0.01")):
            raise ValueError
    except (InvalidOperation, ValueError):
        raise ValueError("Введите неотрицательную сумму с точностью до копеек.") from None
    return n


def number(value, minimum=1, maximum=2147483647):
    if not value.isascii() or not value.isdigit() or len(value) > 10 or not minimum <= int(value) <= maximum:
        raise ValueError(f"Введите целое число от {minimum} до {maximum}.")
    return int(value)


def day(value):
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        result = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Укажите дату в формате ГГГГ-ММ-ДД.") from None
    return result


def options(s, key):
    if key == "responsible_master_id":
        rows = s.execute(text("SELECT id, full_name, login FROM public.available_masters ORDER BY login"))
        return {f"{login} · {name}": pk for pk, name, login in rows}
    queries = {
        "client_id": select(m.Client.id, m.Client.full_name, m.Client.phone),
        "model_id": select(m.DeviceModel.id, m.Manufacturer.name, m.DeviceModel.name).join_from(
            m.DeviceModel, m.Manufacturer),
        "manufacturer_id": select(m.Manufacturer.id, m.Manufacturer.name),
        "device_type_id": select(m.DeviceType.id, m.DeviceType.name),
        "device_id": select(m.Device.id, m.Device.serial_number, m.Client.full_name).join_from(m.Device, m.Client),
        "fault_id": select(m.Fault.id, m.Fault.name),
        "service_id": select(m.Service.id, m.Service.name, m.Service.base_price),
        "part_id": select(m.Part.id, m.Part.sku, m.Part.name),
    }
    if key == "is_active":
        return {"Да": True, "Нет": False}
    if key not in queries:
        return {}
    query = queries[key]
    return {" · ".join(map(str, row)): row[0] for row in s.execute(query.order_by(query.selected_columns[0].desc()))}


def save(s, model, pk, data):
    obj = s.get(model, pk) if pk else model()
    if obj is None:
        raise ValueError("Запись удалена. Обновите список.")
    for key, label in FIELDS[model].items():
        if key == "quantity":
            continue
        col = model.__table__.c[key]
        value = data[key]
        if value == "":
            if not col.nullable:
                raise ValueError(f"Заполните поле «{label}».")
            value = None
        elif key in ("purchase_date", "hired_on"):
            value = day(value)
            if value > date.today():
                raise ValueError("Дата не может быть в будущем.")
        elif key in ("base_price", "purchase_price"):
            value = money(value)
        elif key == "standard_minutes":
            value = number(value)
        elif key == "phone" and (not re.fullmatch(r"\+?[\d ()-]+", value) or not 7 <= len(re.sub(r"\D","",value)) <= 15):
            raise ValueError("Проверьте телефон. Нужно от 7 до 15 цифр.")
        elif key == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Проверьте адрес электронной почты.")
        if isinstance(value, str) and getattr(col.type, "length", None) and len(value) > col.type.length:
            raise ValueError(f"Поле «{label}» допускает до {col.type.length} символов.")
        setattr(obj, key, value)
    s.add(obj)
    s.flush()
    if model is m.Part and not pk:
        s.add(m.PartStock(part_id=obj.id, quantity=number(data["quantity"], 0)))
    return obj.id


def adjust_stock(s, pk, value, incoming):
    stock = s.get(m.PartStock, pk, with_for_update=True)
    if stock is None:
        raise ValueError("Нет записи остатка.")
    stock.quantity = stock.quantity + number(value) if incoming else number(value, 0)


def remove(s, model, pk):
    obj = s.get(model, pk, with_for_update=True)
    if obj is None:
        raise ValueError("Запись уже удалена.")
    if model is m.Part and s.get(m.PartStock, pk).quantity:
        raise ValueError("Нельзя удалить деталь с ненулевым остатком.")
    s.delete(obj)


def current_status():
    return (select(m.OrderStatus.name).select_from(H).join(m.OrderStatus)
            .where(H.order_id == O.id).order_by(H.changed_at.desc(), H.id.desc())
            .limit(1).correlate(O).scalar_subquery())


def listing(model):
    if model is O:
        q = (select(O.id, O.order_number, current_status(), m.Device.serial_number, m.Master.full_name,
                    O.problem_description, O.received_at, O.agreed_cost, O.planned_issue_date)
             .select_from(O).join(m.Device).outerjoin(m.Master))
        labels = ["Номер","Статус","Серийный №","Мастер","Проблема","Принят","Сумма, ₽","План"]
    elif model is m.Device:
        q = (select(model.id, model.serial_number, m.Client.full_name, m.DeviceModel.name, model.purchase_date)
             .select_from(model).join(m.Client).join(m.DeviceModel))
        labels = list(FIELDS[model].values())
    elif model is m.DeviceModel:
        q = (select(model.id, model.name, m.Manufacturer.name, m.DeviceType.name)
             .select_from(model).join(m.Manufacturer).join(m.DeviceType))
        labels = list(FIELDS[model].values())
    elif model is m.Part:
        q = (select(model.id, model.sku, model.name, model.purchase_price, model.description,
                    m.PartStock.quantity, func.public.get_available_quantity(model.id))
             .select_from(model).join(m.PartStock))
        labels = [*FIELDS[model].values(), "Свободно"]
    elif model is m.Warranty:
        q = select(model.id, model.number, O.order_number, model.start_date, model.end_date, model.terms).join_from(model,O,model.order_id==O.id)
        labels = ["Талон","Заказ","Начало","Окончание","Условия"]
    elif model in (R, m.UsedPart):
        cols = [R.status, R.reserved_at] if model is R else [model.unit_price, model.used_at]
        q = select(model.id, model.order_id, m.Part.name, model.quantity, *cols).join_from(model,m.Part)
        labels = ["ID заказа","Деталь","Количество","Статус" if model is R else "Цена, ₽","Дата"]
    else:
        q = select(model.id, *(getattr(model,k) for k in FIELDS[model]))
        labels = list(FIELDS[model].values())
    return q, ["ID", *labels]


def page(s, model, term, field, exact, sort, descending, index):
    q, labels = listing(model)
    cols = list(q.selected_columns)
    if term:
        tests = []
        for col in (cols if field == 0 else [cols[field-1]]):
            val = func.lower(cast(col, String))
            tests.append(val == func.lower(term) if exact else val.contains(func.lower(term.replace(
                "/", "//").replace("%", "/%").replace("_", "/_")), escape="/"))
        q = q.where(or_(*tests))
    total = s.scalar(select(func.count()).select_from(q.subquery()))
    index = min(max(0, index), max(0, (total - 1) // PAGE))
    order = cols[sort].desc() if descending else cols[sort].asc()
    rows = s.execute(q.order_by(order, model.id).offset(index * PAGE).limit(PAGE)).all()
    return rows, total, index
