"""Проверка собственной последней копии в новом временном экземпляре PostgreSQL."""
import hashlib
import json
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
from zipfile import ZipFile

import psycopg2

from app.services.backup import ROOT, BIN, inventory, latest, log, pg, RESTORE_ALERT


def verify(folder, port, password, expected):
    def connect(name):
        return psycopg2.connect(host="127.0.0.1", port=port, user="postgres",
                                password=password, dbname=name, connect_timeout=6)

    db = connect("postgres")
    try:
        db.autocommit = True
        with db.cursor() as cur:
            cur.execute("SHOW data_directory")
            if not Path(cur.fetchone()[0]).samefile(folder / "data"):
                raise RuntimeError("Подключение не к проверочному экземпляру.")
            cur.execute("CREATE ROLE sc_owner NOLOGIN")
            # pg_dump одной базы не содержит глобальные роли PostgreSQL.
            roles = (ROOT / "scripts/access.sql").read_text(encoding="utf-8-sig")
            roles = roles.split("REVOKE CREATE ON SCHEMA",1)[0]
            cur.execute(roles.replace(" LOGIN IN ROLE", " NOLOGIN IN ROLE"))
            extra = (ROOT / "scripts/masters.sql").read_text(encoding="utf-8-sig")
            cur.execute(extra.split("-- Объекты базы", 1)[0])
            cur.execute("CREATE DATABASE service_center OWNER sc_owner TEMPLATE template0")
    finally:
        db.close()
    pg("pg_restore", ["-w","-h","127.0.0.1","-p",port,"-U","postgres","-d","service_center",
                      "--single-transaction","database.dump"], folder,password)
    db = connect("service_center")
    try:
        with db.cursor() as cur:
            actual = inventory(cur)
            for name, result in actual["tables"].items():
                if expected["tables"].get(name) != result:
                    raise RuntimeError(f"Не совпадают данные {name}")
                print(f"{name:24} {result['count']:7}   SHA-256 OK")
            if expected["version"] != actual["version"] or len(actual["tables"]) != len(expected["tables"]):
                raise RuntimeError("Различаются версия миграции или число таблиц.")
            cur.execute("""SELECT count(*), count(*) FILTER (WHERE NOT convalidated)
                           FROM pg_constraint WHERE connamespace='public'::regnamespace AND contype='f'""")
            count, invalid = cur.fetchone()
            if count != 22 or invalid:
                raise RuntimeError(f"Проверка внешних ключей не прошла: {count}, не проверено {invalid}")
            cur.execute("""SELECT count(*) FROM public.parts p LEFT JOIN public.part_stock s ON s.part_id=p.id
                           WHERE s.part_id IS NULL OR public.get_available_quantity(p.id)<0""")
            if cur.fetchone()[0]:
                raise RuntimeError("Ошибка складских остатков.")
            cur.execute("""SELECT count(*) FROM public.repair_orders o WHERE NOT EXISTS
                           (SELECT 1 FROM public.status_history h WHERE h.order_id=o.id)""")
            if cur.fetchone()[0]:
                raise RuntimeError("Заказ без истории статусов.")
            print(f"Миграция {actual['version']}. Внешних ключей {count}. Склад и история в порядке.")
    finally:
        db.close()


def main(after_restore=None):
    files = latest()
    if not files:
        raise RuntimeError("Сначала создайте локальную копию.")
    path = files[0]
    print("Копия", path.name)
    with tempfile.TemporaryDirectory(prefix="sc_restore_") as tmp:
        folder = Path(tmp)
        with ZipFile(path) as archive:
            expected = json.loads(archive.read("manifest.json"))
            archive.extract("database.dump", folder)
        with (folder / "database.dump").open("rb") as file:
            if hashlib.file_digest(file,"sha256").hexdigest() != expected["dump_sha256"]:
                raise RuntimeError("Архив повреждён.")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = str(sock.getsockname()[1])
        password = secrets.token_urlsafe(32)
        key = folder / "init.txt"
        key.write_text(password + "\n",encoding="ascii")
        pg("initdb",["-D","data","-U","postgres","-A","scram-sha-256","--pwfile=init.txt",
                     "--no-locale","-E","UTF8"],folder)
        key.unlink()
        print(f"Создан чистый экземпляр на 127.0.0.1:{port}")
        # Сервер PostgreSQL продолжает работать после выхода pg_ctl.
        # Не используем PIPE для запуска фонового процесса в Windows.
        command = [str(BIN / "pg_ctl.exe"), "-D", "data", "-l", "server.log",
                   "-o", f"-p {port} -h 127.0.0.1", "-w", "-t", "45", "start"]
        try:
            print("Запускаю временный сервер…", flush=True)
            result = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                raise RuntimeError(f"pg_ctl не запустил сервер, код {result.returncode}")
            print("Сервер запущен. Восстанавливаю дамп и сравниваю данные…", flush=True)
            verify(folder,port,password,expected)
            if after_restore is not None:
                after_restore(folder, port, password)
        finally:
            if (folder / "data/postmaster.pid").exists():
                print("Останавливаю временный сервер…", flush=True)
                pg("pg_ctl",["-D","data","-m","fast","-w","stop"],folder)
    message = "RESTORE OK | 19 таблиц | " + path.name
    print(message)
    log(message)
    RESTORE_ALERT.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        reason = str(error) if isinstance(error,RuntimeError) else type(error).__name__
        log("ОШИБКА восстановления | "+reason)
        RESTORE_ALERT.write_text("Ошибка восстановления: "+reason,encoding="utf-8")
        raise SystemExit("Ошибка восстановления: "+reason)
