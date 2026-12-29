from pathlib import Path
from dotenv import dotenv_values
from psycopg2 import sql
from psycopg2.extensions import encrypt_password
from sqlalchemy import URL, create_engine, text
from sqlalchemy.pool import NullPool

ROLES = {
    "sc_admin": "Администратор",
    "sc_receptionist": "Приёмщик",
    "sc_master": "Мастер",
    "sc_storekeeper": "Кладовщик",
}
BASE_ACCOUNTS = ("admin_sc", "receptionist", "master_01", "storekeeper")
MASTERS = tuple(f"master_{i:02}" for i in range(1, 21))
EMPLOYEES = ("receptionist", *MASTERS, "storekeeper")
ACCOUNTS = ("admin_sc", *EMPLOYEES)


def make_engine(login, password):
    root = Path(__file__).resolve().parents[2]
    # Для рабочего места достаточно файла .env.client без пароля владельца.
    config = root / ".env.client"
    data = dotenv_values(config if login != "postgres" and config.exists() else root / ".env", interpolate=False)
    if not all(data.get(k) for k in ("DB_HOST","DB_PORT","DB_NAME")):
        raise ValueError("Проверьте DB_HOST, DB_PORT и DB_NAME.")
    url = URL.create("postgresql+psycopg2", username=login, password=password,
                     host=data["DB_HOST"], port=int(data["DB_PORT"]), database=data["DB_NAME"])
    return create_engine(url, poolclass=NullPool, hide_parameters=True,
                         connect_args={"connect_timeout": 5, "require_auth": "scram-sha-256"})


def sign_in(login, password):
    if login not in ACCOUNTS or not password:
        raise ValueError("Введите логин сотрудника и пароль.")
    engine = make_engine(login, password)
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT u.id, u.master_id, r.rolname
            FROM public.app_users u
            JOIN pg_catalog.pg_roles r ON pg_has_role(session_user, r.oid, 'USAGE')
            WHERE u.login = session_user AND r.rolname IN
                ('sc_admin','sc_receptionist','sc_master','sc_storekeeper')
        """)).one()
    return engine, row


def set_password(cursor, login, password):
    if login not in ACCOUNTS or len(password) < 12 or not password.strip() or "\x00" in password:
        raise ValueError("Пароль должен содержать минимум 12 символов.")
    verifier = encrypt_password(password, login, cursor.connection, algorithm="scram-sha-256")
    cursor.execute(sql.SQL("ALTER ROLE {} PASSWORD %s").format(sql.Identifier(login)), (verifier,))


def change_password(engine, password):
    with engine.begin() as conn:
        with conn.connection.driver_connection.cursor() as cursor:
            set_password(cursor, engine.url.username, password)


def accounts(engine):
    with engine.connect() as conn:
        return conn.execute(text("""
            SELECT r.rolname, r.rolcanlogin
            FROM pg_catalog.pg_roles r JOIN public.app_users u ON u.login = r.rolname
            WHERE r.rolname IN ('receptionist','storekeeper') OR r.rolname ~ '^master_(0[1-9]|1[0-9]|20)$'
            ORDER BY r.rolname
        """)).all()


def set_enabled(engine, login, enabled):
    with engine.begin() as conn:
        conn.execute(text("SELECT public.set_account_enabled(:login, :enabled)"),
                     {"login": login, "enabled": enabled})
