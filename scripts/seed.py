"""Запуск из корня проекта: uv run python -m scripts.seed"""
from collections import Counter
from datetime import datetime, timedelta
from random import Random

from faker import Faker
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import models as m
from app.database.connection import create_database_engine
from scripts.catalog import MODELS, REPAIRS, STATUSES


def save(session, rows):
    """После flush объекты получают настоящие ID, коммита ещё нет."""
    session.add_all(rows)
    session.flush()


def check_database(session):
    db, user = session.execute(text("SELECT current_database(), current_user")).one()
    if (db, user) != ("service_center", "sc_owner"):
        raise ValueError("Ожидалось подключение sc_owner к service_center.")
    if session.scalars(text("SELECT version_num FROM public.alembic_version")).all() != ["007"]:
        raise ValueError("Генератор рассчитан на ревизию 007 до установки триггеров.")

    # В списке только фиксированные имена таблиц из ORM-моделей.
    tables = list(m.Base.metadata.tables.values())
    names = ", ".join(table.name for table in tables)
    session.execute(text(f"LOCK TABLE {names} IN SHARE ROW EXCLUSIVE MODE NOWAIT"))
    for table in tables:
        if table.name != "order_statuses" and session.scalar(select(table).limit(1)) is not None:
            raise ValueError(f"В таблице {table.name} уже есть данные. Загрузка отменена.")

    statuses = {row.name: row.id for row in session.scalars(select(m.OrderStatus))}
    if set(statuses) != set(STATUSES):
        raise ValueError("Проверьте девять статусов из миграции 003.")
    return statuses


def make_catalog(session):
    kinds = {name: m.DeviceType(name=name) for name in MODELS}
    brands = {}
    for group in MODELS.values():
        for brand in group:
            brands[brand] = m.Manufacturer(name=brand)
    save(session, list(kinds.values()) + list(brands.values()))

    models = []
    repairs = {}
    for kind, group in MODELS.items():
        for brand, names in group.items():
            for name in names:
                model = m.DeviceModel(name=name, device_type_id=kinds[kind].id,
                                      manufacturer_id=brands[brand].id)
                models.append((kind, brand, model))
        repairs[kind] = []
        for complaint, fault, service, part, price, cost, minutes in REPAIRS[kind]:
            work = m.Service(name=service, base_price=price, standard_minutes=minutes)
            repairs[kind].append((complaint, m.Fault(name=fault), work, part, cost))

    save(session, [model for _, _, model in models])
    for group in repairs.values():
        save(session, [fault for _, fault, _, _, _ in group])
        save(session, [work for _, _, work, _, _ in group])

    parts = {}
    for kind, brand, model in models:
        for _, fault, _, part, cost in repairs[kind]:
            variants = []
            for label, percent in [("Стандарт", 85), ("Плюс", 100), ("Премиум", 125)]:
                variants.append(m.Part(
                    sku=f"SC-{model.id:04}-{fault.id:03}-{percent}",
                    name=f"{part} для {brand} {model.name} ({label})",
                    purchase_price=cost * percent // 100
                ))
            parts[model.id, fault.id] = variants
    save(session, [part for variants in parts.values() for part in variants])
    return models, repairs, parts


def make_staff(session, fake, today):
    masters = [m.Master(full_name=fake.name(), phone=f"+7 (000) 900-{i:04}",
                        hired_on=today - timedelta(days=1200 + i * 30),
                        specialization=kind)
               for i, kind in enumerate(list(MODELS) * 5, 1)]
    save(session, masters)
    users = [m.AppUser(login=f"master_{i:02}", master_id=master.id)
             for i, master in enumerate(masters, 1)]
    reception = m.AppUser(login="receptionist")
    save(session, users + [reception, m.AppUser(login="storekeeper"), m.AppUser(login="admin_sc")])
    team = {kind: [] for kind in MODELS}
    for master, user in zip(masters, users):
        team[master.specialization].append((master.id, user.id))
    return reception.id, team


def make_devices(session, fake, rng, today, models):
    clients = [m.Client(
        full_name=fake.name(), phone=f"+7 (000) {i // 10000:03}-{i % 10000:04}",
        email=f"client{i}@example.test",
        registered_at=today - timedelta(days=rng.randint(765, 1050))
    ) for i in range(1, 2001)]
    save(session, clients)
    devices = []
    for i in range(3000):
        kind, _, model = rng.choice(models)
        owner = clients[i] if i < len(clients) else rng.choice(clients)
        device = m.Device(model_id=model.id, client_id=owner.id,
                          serial_number=f"SC{rng.randrange(10000, 99999)}-{i+1:05}",
                          purchase_date=today.date() - timedelta(days=rng.randint(770, 1600)))
        devices.append((kind, device))
    save(session, [device for _, device in devices])
    rng.shuffle(devices)
    return devices


def timeline(start, state, rng):
    """Время стадий относительно приёма. Номера здесь — позиции в STATUSES, не ID БД."""
    wait = rng.random() < 0.25
    repair = start + timedelta(days=rng.randint(2, 4) if wait else 1)
    events = [
        (1, start), (2, start + timedelta(minutes=30)),
        (3, start + timedelta(hours=1)), (4, start + timedelta(hours=2))
    ]
    if state == 9:
        events = events[:3] + [(9, start + timedelta(hours=2))]
    else:
        if wait or state == 5:
            events.append((5, start + timedelta(hours=3)))
        events += [(6, repair), (7, repair + timedelta(hours=5)),
                   (8, repair + timedelta(days=1))]
        events = [(step, at) for step, at in events if step <= state]
    return dict(events)


def make_orders(session, requests, catalog, staff, statuses, rng, active, used):
    repairs, parts = catalog
    reception, team = staff
    pending = []
    for number, kind, device, start, state, original, case in requests:
        master_id, author = rng.choice(team[kind])
        options = repairs[kind]
        primary = rng.choices(options, weights=[4, 3, 2, 1])[0]
        if original:
            prior, warranty = original
            if case == "warranty":
                primary = prior
            else:
                primary = rng.choice([item for item in options if item != prior])
        findings = [primary]
        if case == "regular" and rng.random() < 0.18:
            findings.append(rng.choice([item for item in options if item != primary]))
        items = []
        for _, fault, work, _, _ in findings:
            part = rng.choice(parts[device.model_id, fault.id])
            price = part.purchase_price * 13 // 10
            items.append((fault, work, part, price))
        total = sum(work.base_price + price for _, work, _, price in items)
        if case == "warranty":
            total = 0

        times = timeline(start, state, rng)
        order = m.RepairOrder(
            order_number=f"SC-{number:05}", device_id=device.id,
            responsible_master_id=master_id, received_at=start,
            planned_issue_date=start.date() + timedelta(days=6),
            issued_at=times.get(8) or times.get(9),
            problem_description=primary[0], estimated_cost=total if 3 in times else None,
            agreed_cost=total if 4 in times else None, agreed_at=times.get(4),
            source_warranty_id=warranty.id if case == "warranty" else None
        )
        pending.append((order, items, times, author, primary, case))
    save(session, [row[0] for row in pending])

    children = []
    issued = {}
    for order, items, times, author, primary, case in pending:
        for step, at in times.items():
            children.append(m.StatusHistory(
                order_id=order.id, status_id=statuses[STATUSES[step-1]], changed_at=at,
                changed_by=reception if step in (1, 4, 8, 9) else author
            ))
        for index, (fault, work, part, price) in enumerate(items):
            if 3 in times:
                children.append(m.OrderFault(order_id=order.id, fault_id=fault.id,
                                             confirmed=True, diagnosis_note=fault.name))
            if 6 in times:
                done = 7 in times
                children.append(m.PartReservation(
                    order_id=order.id, part_id=part.id, quantity=1,
                    reserved_at=times[6] - timedelta(minutes=15),
                    status="used" if done else "active"
                ))
                if done:
                    started = times[6] + timedelta(hours=2 * index)
                    children.append(m.PerformedWork(
                        order_id=order.id, master_id=order.responsible_master_id,
                        service_id=work.id, started_at=started,
                        finished_at=started + timedelta(minutes=work.standard_minutes),
                        actual_cost=0 if case == "warranty" else work.base_price
                    ))
                    children.append(m.UsedPart(
                        order_id=order.id, part_id=part.id, quantity=1,
                        used_at=started + timedelta(minutes=15),
                        unit_price=0 if case == "warranty" else price
                    ))
                    used[part.id] += 1
                else:
                    active[part.id] += 1

        if 8 in times and case != "warranty":
            begin = times[8].date()
            warranty = m.Warranty(number=f"WT-{order.order_number}", order_id=order.id,
                                  start_date=begin, end_date=begin + timedelta(days=89),
                                  terms="90 календарных дней на выполненные работы")
            children.append(warranty)
            issued[order.device_id] = (primary, warranty)
    save(session, children)
    return issued


def generate(session, statuses, today):
    rng = Random(17)
    fake = Faker("ru_RU")
    fake.seed_instance(17)
    models, repairs, parts = make_catalog(session)
    staff = make_staff(session, fake, today.date())
    devices = make_devices(session, fake, rng, today, models)
    active, used = Counter(), Counter()
    requests = []
    for i, (kind, device) in enumerate(devices[:2500]):
        start = today - timedelta(days=rng.randint(420, 760)) + timedelta(hours=rng.randint(9, 12))
        state = 9 if i >= 350 and rng.random() < 0.07 else 8
        requests.append((i+1, kind, device, start, state, None, "regular"))
    issued = make_orders(session, requests, (repairs, parts), staff, statuses, rng, active, used)

    requests = []
    for i, (kind, device) in enumerate(devices[:2000] + devices[2500:]):
        original = None
        case = "regular"
        state = 8
        if i < 350:
            original = issued[device.id]
            date = original[1].start_date + timedelta(days=rng.randint(7, 75))
            case = "warranty" if i < 250 else "other"
        elif i < 2350:
            date = today.date() - timedelta(days=rng.randint(8, 310))
            state = 9 if rng.random() < 0.08 else 8
        else:
            state = 1 + (i - 2350) % 7
            date = today.date() - timedelta(days=5 if state >= 6 else rng.randint(1, 3))
        start = datetime.combine(date, datetime.min.time()).replace(hour=rng.randint(9, 12))
        requests.append((2501+i, kind, device, start, state, original, case))
    make_orders(session, requests, (repairs, parts), staff, statuses, rng, active, used)

    stock = []
    for variants in parts.values():
        for part in variants:
            opening = used[part.id] + active[part.id] + rng.randint(0, 15)
            stock.append(m.PartStock(part_id=part.id, quantity=opening-used[part.id], updated_at=today))
    save(session, stock)


def main():
    engine = create_database_engine()
    try:
        with Session(engine) as session, session.begin():
            session.execute(text("SET LOCAL search_path TO public"))
            statuses = check_database(session)
            generate(session, statuses, datetime.combine(datetime.now().date(), datetime.min.time()))
            for table in m.Base.metadata.sorted_tables:
                count = session.scalar(select(func.count()).select_from(table))
                print(f"{table.name:22} {count:6}")
        print("Данные сохранены.")
    except (ValueError, SQLAlchemyError) as error:
        raise SystemExit(f"Загрузка отменена: {str(error).splitlines()[0]}") from error
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
