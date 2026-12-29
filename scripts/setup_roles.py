from getpass import getpass, GetPassWarning
from pathlib import Path
import warnings

import psycopg2
from sqlalchemy.exc import SQLAlchemyError

from app.services.auth import BASE_ACCOUNTS as ACCOUNTS, make_engine, set_password


def main():
    warnings.simplefilter("error", GetPassWarning)
    engine = make_engine("postgres", getpass("Пароль postgres: "))
    with engine.begin() as conn:
        with conn.connection.driver_connection.cursor() as cur:
            cur.execute("SET LOCAL search_path = pg_catalog, public")
            cur.execute("SELECT version_num FROM public.alembic_version")
            if cur.fetchall() != [("008",)]:
                raise ValueError("Сначала примените миграцию 008.")
            cur.execute("SELECT count(*) FROM public.app_users WHERE login IN %s", (ACCOUNTS,))
            if cur.fetchone()[0] != len(ACCOUNTS):
                raise ValueError("Нет демонстрационных сотрудников. Проверьте этап 5.")
            names = ACCOUNTS + ("sc_admin","sc_receptionist","sc_master","sc_storekeeper","sc_lock_manager")
            cur.execute("SELECT rolname FROM pg_roles WHERE rolname IN %s", (names,))
            existing = [row[0] for row in cur.fetchall()]
            if existing:
                raise ValueError("Роли уже существуют. Изменений нет. " + ", ".join(existing))
            passwords = {}
            for login in ACCOUNTS:
                value = getpass(f"Новый пароль для {login} (от 12 символов): ")
                if len(value) < 12 or not value.strip() or value in passwords.values():
                    raise ValueError("Нужны разные пароли длиной от 12 символов.")
                if value != getpass("Повторите пароль: "):
                    raise ValueError("Пароли не совпадают.")
                passwords[login] = value
            cur.execute(Path(__file__).with_name("access.sql").read_text(encoding="utf-8"))
            for login, value in passwords.items():
                set_password(cur, login, value)
            cur.execute("""SELECT count(*) FROM pg_authid
                           WHERE rolname IN %s AND rolpassword LIKE 'SCRAM-SHA-256$%%'""", (ACCOUNTS,))
            if cur.fetchone()[0] != 4:
                raise ValueError("Не удалось проверить SCRAM.")
    print("Готово. Созданы 4 учётные записи с SCRAM-SHA-256.")


if __name__ == "__main__":
    try:
        main()
    except GetPassWarning:
        raise SystemExit("Используйте обычный терминал PowerShell с поддержкой скрытого ввода.")
    except (ValueError, UnicodeError) as exc:
        raise SystemExit(str(exc) if not isinstance(exc, UnicodeError) else "Проверьте пароль и подключение.")
    except (SQLAlchemyError, psycopg2.Error) as exc:
        error = getattr(exc, "orig", exc)
        raise SystemExit(f"Ошибка PostgreSQL {error.pgcode or ''}. " +
                         (error.diag.message_primary or "Проверьте пароль postgres и локальный сервер."))
