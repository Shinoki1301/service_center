"""Однократное подключение master_02 … master_20 к учебной базе."""
from getpass import getpass, GetPassWarning
from pathlib import Path
import secrets
import tkinter as tk
from tkinter import ttk, messagebox
import warnings

import psycopg2
from psycopg2 import sql
from sqlalchemy.exc import SQLAlchemyError

from app.services import auth


def show_passwords(passwords):
    window = tk.Tk()
    window.title("Новые пароли мастеров")
    ttk.Label(window, text="Сохраните пароли в менеджере паролей. Повторно они не показываются.",
              padding=12).pack()
    box = tk.Text(window, width=48, height=19, font=("Consolas", 11))
    box.insert("1.0", "\n".join(f"{name}    {value}" for name, value in passwords.items()))
    box.configure(state="disabled")
    box.pack(padx=12)
    confirmed = False

    def confirm():
        nonlocal confirmed
        if messagebox.askyesno("Установка", "Пароли сохранены? Создать 19 учётных записей?"):
            confirmed = True
            window.destroy()

    ttk.Button(window, text="Пароли сохранены, продолжить", command=confirm).pack(pady=12)
    window.mainloop()
    return confirmed


def main():
    warnings.simplefilter("error", GetPassWarning)
    engine = auth.make_engine("postgres", getpass("Пароль postgres: "))
    if engine.url.host not in ("localhost", "127.0.0.1") or engine.url.database != "service_center":
        raise ValueError("Ожидается локальная база service_center.")
    with engine.begin() as conn:
        with conn.connection.driver_connection.cursor() as cur:
            cur.execute("SET LOCAL search_path = pg_catalog, public")
            cur.execute("SELECT version_num FROM public.alembic_version")
            if cur.fetchall() != [("008",)]:
                raise ValueError("Ожидается версия 008.")
            cur.execute("SELECT count(DISTINCT master_id) FROM public.app_users WHERE login IN %s",
                        (auth.MASTERS,))
            if cur.fetchone()[0] != 20:
                raise ValueError("Проверьте привязки двадцати мастеров в app_users.")
            cur.execute("SELECT rolname FROM pg_roles WHERE rolname IN %s", (auth.ACCOUNTS,))
            found = {row[0] for row in cur.fetchall()}
            if found != set(auth.BASE_ACCOUNTS):
                raise ValueError("Нужны исходные четыре логина без master_02 … master_20. Повторная установка запрещена.")
            passwords = {name: secrets.token_urlsafe(18) for name in auth.MASTERS[1:]}
            if not show_passwords(passwords):
                raise ValueError("Отменено. Роли не изменены.")
            cur.execute(Path(__file__).with_name("masters.sql").read_text(encoding="utf-8-sig"))
            for name, value in passwords.items():
                auth.set_password(cur, name, value)
                cur.execute(sql.SQL("ALTER ROLE {} LOGIN").format(sql.Identifier(name)))
            cur.execute("""SELECT count(*) FROM pg_authid WHERE rolname IN %s AND rolcanlogin
                           AND pg_has_role(oid,'sc_master','USAGE') AND rolpassword LIKE 'SCRAM-SHA-256$%%'""",
                        (auth.MASTERS[1:],))
            if cur.fetchone()[0] != 19:
                raise ValueError("Не все роли настроены. Изменения отменены.")
    print("MASTERS OK | Добавлено 19 логинов. Прежние пароли сохранены.")


if __name__ == "__main__":
    try:
        main()
    except GetPassWarning:
        raise SystemExit("Используйте PowerShell со скрытым вводом пароля.")
    except UnicodeError:
        raise SystemExit("Проверьте пароль postgres и локальный сервер.")
    except ValueError as exc:
        raise SystemExit(str(exc))
    except (SQLAlchemyError, psycopg2.Error) as exc:
        err = getattr(exc, "orig", exc)
        raise SystemExit(getattr(getattr(err, "diag", None), "message_primary", None)
                         or "Проверьте подключение к PostgreSQL.")
