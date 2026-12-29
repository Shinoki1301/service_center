"""Сквозная проверка только на временном экземпляре из check_restore."""
import csv
from datetime import timedelta
from pathlib import Path
import secrets
from uuid import uuid4

import psycopg2
from psycopg2 import sql
from openpyxl import load_workbook
from sqlalchemy import URL, create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.database import models as m
from app.services import auth, catalog, orders, reports, report_export, stock_import
from app.services.business_logic import calculate_order_total, get_available_quantity, is_warranty_valid
from scripts import check_restore


def check(ok, label):
    if not ok:
        raise AssertionError(label)
    print("OK —", label, flush=True)


def expect_refusal(operation, message):
    try:
        operation()
    except ValueError as exc:
        check(message in str(exc), f"Ожидаемый отказ — {message}")
    else:
        raise AssertionError("Ожидался отказ — " + message)


def test_connections(folder, port, password):
    # Пароли существуют только до остановки тестового PostgreSQL.
    credentials = {name: secrets.token_urlsafe(24) for name in auth.ACCOUNTS}
    db = psycopg2.connect(host="127.0.0.1", port=port, dbname="service_center",
                          user="postgres", password=password, connect_timeout=6)
    try:
        with db, db.cursor() as cur:
            cur.execute("SHOW data_directory")
            if str(port) == "5432" or not Path(cur.fetchone()[0]).samefile(folder / "data"):
                raise RuntimeError("Разрешена только временная база проверки.")
            cur.execute("SELECT to_regclass('public.available_masters')")
            if not cur.fetchone()[0]:
                raise ValueError("После установки мастеров создайте новую локальную копию.")
            for name, value in credentials.items():
                cur.execute(sql.SQL("ALTER ROLE {} LOGIN").format(sql.Identifier(name)))
                auth.set_password(cur, name, value)
    finally:
        db.close()

    def connect(name, value):
        url = URL.create("postgresql+psycopg2", username=name, password=value,
                         host="127.0.0.1", port=int(port), database="service_center")
        return create_engine(url, poolclass=NullPool, hide_parameters=True,
                             connect_args={"connect_timeout":6, "require_auth":"scram-sha-256"})

    engines = {name: connect(name, value) for name, value in credentials.items()}
    new_password = secrets.token_urlsafe(24)
    auth.change_password(engines["storekeeper"], new_password)
    engines["storekeeper"] = connect("storekeeper", new_password)
    admin = engines["admin_sc"]
    check(len(auth.accounts(admin)) == 22, "Администратор видит 22 сотрудника")
    desk = engines["receptionist"]
    with Session(desk) as s:
        before = catalog.options(s, "responsible_master_id")
        mid = s.scalar(text("SELECT id FROM public.available_masters WHERE login='master_20'"))
        check(mid is not None, "Мастер 20 доступен для проверки")
    auth.set_enabled(admin, "master_20", False)
    with Session(desk) as s:
        check(mid not in catalog.options(s, "responsible_master_id").values(), "Заблокированный мастер скрыт")
        expect_refusal(lambda: orders.assign(s, m.RepairOrder(), {"responsible_master_id": mid}),
                       "Мастер недоступен")
    auth.set_enabled(admin, "master_20", True)
    with Session(desk) as s:
        check(catalog.options(s, "responsible_master_id") == before, "Выбор мастера восстановлен")
    auth.set_enabled(admin, "master_01", False)
    check(not dict(auth.accounts(admin))["master_01"], "Блокировка мастера")
    auth.set_enabled(admin, "master_01", True)
    check(dict(auth.accounts(admin))["master_01"], "Разблокировка мастера")
    return engines


def test_access(engines):
    users = {}
    for login, engine in engines.items():
        with Session(engine) as s:
            row = s.execute(text("""
                SELECT u.id, u.master_id, r.rolname FROM public.app_users u
                JOIN pg_roles r ON pg_has_role(session_user,r.oid,'USAGE')
                WHERE u.login=session_user AND r.rolname IN
                    ('sc_admin','sc_master','sc_receptionist','sc_storekeeper')
            """)).one()
            for model in catalog.SECTIONS[row.rolname]:
                catalog.page(s, model, "", 0, False, 0, True, 0)
            users[login] = row
            if row.rolname == orders.MASTER:
                foreign = s.scalar(select(m.RepairOrder.id).where(
                    m.RepairOrder.responsible_master_id.is_distinct_from(row.master_id)).limit(1))
                check(row.master_id is not None and foreign is None, f"{login} не видит чужих заказов")
            users.setdefault(row.rolname, row)
            check(s.scalar(text("SELECT session_user")) == login, f"Вход и списки {login} / {row.rolname}")
    check(set(auth.ROLES) <= users.keys(), "Четыре разные роли")
    check(len({users[name].master_id for name in auth.MASTERS}) == 20, "20 разных мастеров")
    with Session(engines["master_01"]) as s:
        mid = users[orders.MASTER].master_id
        foreign = s.scalar(select(m.RepairOrder.id).where(
            m.RepairOrder.responsible_master_id.is_distinct_from(mid)).limit(1))
        check(mid is not None and foreign is None, "Мастер не видит чужие заказы")
    with Session(engines["storekeeper"]) as s:
        check(not s.scalar(text("SELECT has_table_privilege('public.clients','SELECT')")),
              "Кладовщику закрыты клиенты")
    return users


def test_repair(engines, users):
    desk = engines["receptionist"]
    master = engines["master_01"]
    store = engines["storekeeper"]
    code = "QA-" + uuid4().hex[:12]
    with Session(desk) as s, s.begin():
        data = dict(full_name="Тестовый клиент", phone="+70000001234", email="")
        client = catalog.save(s, m.Client, None, data)
        data["full_name"] = "Проверка " + code
        catalog.save(s, m.Client, client, data)
        rows, total, _ = catalog.page(s,m.Client,code,0,False,0,False,0)
        check(total == 1 and rows[0][0] == client, "Добавление, редактирование и поиск клиента")
        first, count, _ = catalog.page(s,m.Client,"",0,False,0,False,0)
        second, _, _ = catalog.page(s,m.Client,"",0,False,0,False,1)
        check(count > catalog.PAGE and len(first)==catalog.PAGE and first[-1][0]<second[0][0],
              "Сортировка и переход между страницами")
        exact, count, _ = catalog.page(s,m.Client,data["full_name"],2,True,0,False,0)
        check(count == 1 and exact[0][0]==client,"Точный фильтр по ФИО")
        model = s.scalar(select(m.DeviceModel.id).limit(1))
        device = catalog.save(s,m.Device,None,dict(serial_number=code,model_id=model,
                                                    purchase_date="",client_id=client))
        other = s.scalar(select(m.Device.id).where(m.Device.id != device).limit(1))
        fault = s.scalar(select(m.Fault.id).limit(1))
        service = s.scalar(select(m.Service.id).limit(1))
        temp = catalog.save(s, m.Client, None, data)
        catalog.remove(s,m.Client,temp)
        s.flush()
        check(s.get(m.Client,temp) is None, "Удаление несвязанного клиента")
    with Session(store) as s, s.begin():
        part = catalog.save(s,m.Part,None,dict(sku=code,name="Разъём",purchase_price="350",
                                               quantity="3",description=""))

    def act(role, pk, action, **values):
        engine = desk if role == orders.DESK else master
        with Session(engine) as s, s.begin():
            return orders.apply_action(s, users[role], pk, action, values)

    def receive(device_id, warranty=""):
        return act(orders.DESK,None,orders.NEW,device_id=device_id,
                   responsible_master_id=users[orders.MASTER].master_id,
                   problem_description="Не заряжается",planned="",warranty=warranty)

    def prepare(pk):
        act(orders.MASTER,pk,orders.START)
        act(orders.MASTER,pk,orders.FAULT,fault_id=fault,note="Повреждение разъёма")
        act(orders.MASTER,pk,orders.QUOTE,cost="1500")
        act(orders.DESK,pk,orders.AGREE,cost="1500")
        act(orders.MASTER,pk,orders.RESERVE,part_id=part,qty="1")

    pk = receive(device)
    with Session(engines["master_02"]) as s:
        check(s.get(m.RepairOrder, pk) is None, "Второй мастер не видит новый заказ первого")
    prepare(pk)
    with Session(master) as s:
        reserve_id = orders.active(s,pk)[0].id
        check(get_available_quantity(s,part)==2 and s.get(m.PartStock,part).quantity==3,
              "Резерв одной детали из трёх")
    try:
        act(orders.MASTER,pk,orders.RESERVE,part_id=part,qty="3")
    except DBAPIError as exc:
        check(exc.orig.pgcode=="P0001" and "Недостаточно" in str(exc.orig),
              "Триггер запретил превышение остатка")
    else:
        raise AssertionError("Принят избыточный резерв")
    act(orders.MASTER,pk,orders.REPAIR)
    act(orders.MASTER,pk,orders.USE,reserve=reserve_id,price="500")
    act(orders.MASTER,pk,orders.WORK,service_id=service,cost="1500")
    act(orders.MASTER,pk,orders.READY)
    with Session(master) as s:
        check(calculate_order_total(s,pk)==2000 and get_available_quantity(s,part)==2
              and s.get(m.PartStock,part).quantity==2,"Итого 2000 ₽, остаток 2 без двойного списания")
    def issue():
        act(orders.DESK,pk,orders.ISSUE,days="90",terms="Гарантия на ремонт")
    expect_refusal(issue,"повторное согласование")
    with Session(desk) as s:
        check(s.get(m.RepairOrder,pk).issued_at is None,"После отказа устройство не выдано")
    act(orders.DESK,pk,orders.AGREE,cost="2000")
    issue()
    with Session(desk) as s:
        ticket = s.scalar(select(m.Warranty).where(m.Warranty.order_id==pk))
        check(ticket is not None and (ticket.end_date-ticket.start_date).days==89
              and is_warranty_valid(s,ticket.id,ticket.end_date)
              and not is_warranty_valid(s,ticket.id,ticket.end_date+timedelta(days=1)),
              "Гарантия 90 дней с учётом даты выдачи")
        number, warranty_id = ticket.number, ticket.id
    expect_refusal(lambda:receive(other,number),"другому устройству")
    repeat = receive(device,number)
    with Session(desk) as s:
        check(s.get(m.RepairOrder,repeat).source_warranty_id==warranty_id,"Повтор по своему талону")
    prepare(repeat)
    act(orders.DESK,repeat,orders.CANCEL,reason="Отказ клиента")
    with Session(master) as s:
        check(not orders.active(s,repeat) and get_available_quantity(s,part)==2
              and s.get(m.PartStock,part).quantity==2,"Отмена освободила резерв без списания")


def test_files(folder, engines, users):
    report = None
    for login, engine in engines.items():
        with engine.connect() as conn:
            role = conn.scalar(text("""SELECT rolname FROM pg_roles WHERE
                rolname IN ('sc_admin','sc_receptionist','sc_master','sc_storekeeper')
                AND pg_has_role(session_user,oid,'USAGE')"""))
        for title in reports.ACCESS[role]:
            item = reports.generate(engine,title,"2000-01-01","2099-12-31","1")
            if not item.rows or item.author != login:
                raise AssertionError(title)
            if role == orders.MASTER and title == reports.OUTPUT:
                check({r[0] for r in item.rows}=={users[login].master_id},"Выработка только своего мастера")
            if login == "admin_sc" and title == reports.DURATION:
                report = item
    check(report is not None,"Все разрешённые отчёты сформированы")
    store = engines["storekeeper"]
    expect_refusal(lambda: reports.generate(store,reports.OUTPUT,"2025-01-01","2026-12-31","1"),"недоступен")
    for ext in ("csv","xlsx"):
        report_export.export(engines["admin_sc"],folder / ("result."+ext),report)
    book = load_workbook(folder/"result.xlsx")
    with (folder/"result.csv").open(encoding="utf-8-sig",newline="") as file:
        csv_rows = list(csv.reader(file, delimiter=";"))
    check(book.active["B1"].value==csv_rows[0][1]==report.title and
          book.active.max_row==len(csv_rows)==len(report.rows)+6,"CSV и XLSX — название и число строк")
    book.close()
    examples = Path(__file__).resolve().parents[1] / "examples"
    invalid = stock_import.preview(store,examples/"delivery_errors.csv")
    check(sum(bool(row.error) for row in invalid)==6,"Шесть ошибок CSV")
    valid = stock_import.preview(store,examples/"delivery_ok.csv")
    if any(row.error for row in valid):
        raise AssertionError("Проверьте демонстрационные артикулы в examples")
    ordered = sorted(valid,key=lambda row:row.part_id)
    first, last = ordered[0], ordered[-1]
    with Session(store) as s, s.begin():
        catalog.adjust_stock(s,last.part_id,"1",True)
    expect_refusal(lambda:stock_import.post(store,valid),"изменились")
    with Session(store) as s:
        check(s.get(m.PartStock,first.part_id).quantity==first.stock,"При конфликте отменена вся поставка")
    valid = stock_import.preview(store,examples/"delivery_ok.csv")
    stock_import.post(store,valid)
    with Session(store) as s:
        check(all(s.get(m.PartStock,row.part_id).quantity==row.stock+int(row.amount)
                  for row in valid),"Проведение трёх позиций CSV")


def run(folder,port,password):
    print("Проверки на временной копии", flush=True)
    engines = test_connections(folder,port,password)
    try:
        users = test_access(engines)
        test_repair(engines,users)
        test_files(folder,engines,users)
    finally:
        for engine in engines.values():
            engine.dispose()


if __name__ == "__main__":
    check_restore.main(after_restore=run)
    print("PROJECT TESTS OK")
