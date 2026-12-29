"""Резервная копия service_center. Запускается только на ПК администратора."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile

import psycopg2
from psycopg2 import sql
from dotenv import dotenv_values

from app.database.models import Base

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "backups"
LOG = FOLDER / "backup.log"
ALERT = FOLDER / "error.txt"
RESTORE_ALERT = FOLDER / "restore_error.txt"
BIN = Path("C:/Program Files/PostgreSQL/18/bin")
PATTERN = re.compile(r"service_center_\d{8}_\d{6}_\d{6}\.zip")
KEEP = 7


def log(message):
    FOLDER.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as file:
        file.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} | {message}\n")


def pg(tool, args, folder, password=None, timeout=180):
    # Не передаём параметры подключения и токен из окружения в дочерние процессы.
    env = {k:v for k,v in os.environ.items() if not k.startswith(("PG","DB_","YANDEX_"))}
    env["PGCONNECT_TIMEOUT"] = "8"
    env["PGCLIENTENCODING"] = "UTF8"
    if password is not None:
        env["PGPASSFILE"] = "pass.conf"
        escaped = password.replace("\\", "\\\\").replace(":", "\\:")
        if "\n" in escaped or "\r" in escaped:
            raise RuntimeError("Пароль с переносом строки не поддерживается.")
        (folder / "pass.conf").write_text("*:*:*:*:" + escaped + "\n",encoding="utf-8")
    try:
        result = subprocess.run([str(BIN / (tool + ".exe")), *args], cwd=folder, env=env,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            detail = result.stderr.decode("utf-8","replace").strip().splitlines()
            first = detail[0][:240] if detail else f"код {result.returncode}"
            raise RuntimeError(f"{tool} — {first}")
    finally:
        if password is not None:
            (folder / "pass.conf").unlink(missing_ok=True)


def inventory(cur):
    # Одинаковый формат дат и стабильный порядок строк в обеих базах.
    cur.execute("SET LOCAL DateStyle TO 'ISO, YMD'")
    cur.execute("SELECT version_num FROM public.alembic_version")
    version = cur.fetchone()[0]
    tables = {}
    for table in sorted(Base.metadata.tables.values(), key=lambda t:t.name):
        keys = sql.SQL(", ").join(sql.Identifier(c.name) for c in table.primary_key)
        query = sql.SQL("SELECT row_to_json(t)::text FROM public.{} t ORDER BY {}").format(
            sql.Identifier(table.name), keys)
        cur.execute(query)
        digest = hashlib.sha256()
        count = 0
        for (row,) in cur:
            digest.update((row + "\n").encode("utf-8"))
            count += 1
        tables[table.name] = {"count": count, "sha256": digest.hexdigest()}
    return {"version": version, "tables": tables}


def create():
    config = dotenv_values(ROOT / ".env", interpolate=False)
    if (config.get("DB_NAME") != "service_center" or config.get("DB_USER") != "sc_owner"
            or config.get("DB_HOST") not in ("localhost","127.0.0.1") or not config.get("DB_PASSWORD")):
        raise RuntimeError("Проверьте параметры локальной базы service_center и sc_owner в .env.")
    password = config["DB_PASSWORD"]
    port = config.get("DB_PORT","5432")
    host = config["DB_HOST"]
    FOLDER.mkdir(exist_ok=True)
    target = FOLDER / f"service_center_{datetime.now():%Y%m%d_%H%M%S_%f}.zip"
    with tempfile.TemporaryDirectory(dir=FOLDER) as temp:
        folder = Path(temp)
        db = psycopg2.connect(host=host, port=port, dbname="service_center", user="sc_owner",
                              password=password, connect_timeout=8)
        try:
            db.set_session(isolation_level="REPEATABLE READ", readonly=True)
            with db.cursor() as cur:
                cur.execute("SELECT pg_export_snapshot()")
                snapshot = cur.fetchone()[0]
                info = inventory(cur)
                pg("pg_dump", ["-w","-h",host,"-p",port,"-U","sc_owner","-Fc",
                               "--snapshot="+snapshot,"-f","database.dump","service_center"], folder,password)
        finally:
            db.close()
        pg("pg_restore", ["--list","database.dump"], folder)
        dump = folder / "database.dump"
        with dump.open("rb") as file:
            info["dump_sha256"] = hashlib.file_digest(file,"sha256").hexdigest()
        archive = folder / "ready.zip"
        with ZipFile(archive,"w") as out:
            out.write(dump,"database.dump")
            out.writestr("manifest.json",json.dumps(info,indent=2))
        archive.rename(target)
    return target


def latest():
    return sorted((p for p in FOLDER.glob("service_center_*.zip")
                   if PATTERN.fullmatch(p.name) and p.is_file() and not p.is_symlink()),reverse=True)


def rotate_local():
    for old in latest()[KEEP:]:
        old.unlink()
        log(f"Ротация | удалена старая локальная копия {old.name}")


def run(local=False):
    stage = "Создание локальной копии"
    try:
        log(stage)
        path = create()
        log(f"Локальная копия готова | {path.name} | {path.stat().st_size} байт")
        stage = "Локальная ротация"
        rotate_local()
        if not local:
            stage = "Яндекс Диск"
            from app.services.disk import upload
            token = dotenv_values(ROOT / ".env.backup",interpolate=False).get("YANDEX_TOKEN")
            if not token:
                raise RuntimeError("Укажите YANDEX_TOKEN в .env.backup. Локальная копия сохранена.")
            upload(path,token)
            log(f"Яндекс Диск | проверено | {path.name}")
            ALERT.unlink(missing_ok=True)
        log("Готово | " + ("только локально" if local else "локально и в облаке"))
        return path
    except Exception as error:
        reason = str(error) if isinstance(error,RuntimeError) else type(error).__name__
        message = f"{stage} — {reason}"
        log("ОШИБКА | " + message)
        ALERT.write_text(message,encoding="utf-8")
        raise RuntimeError(message) from None
