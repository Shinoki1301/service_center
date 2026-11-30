from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database.connection import create_database_engine


def main():
    engine = create_database_engine()

    try:
        with engine.connect() as connection:
            query = text("""
                SELECT
                    current_database(),
                    current_user
            """)

            result = connection.execute(query).one()

            print("Подключение установлено")
            print("База данных:", result[0])
            print("Пользователь:", result[1])

    except SQLAlchemyError as error:
        print("Ошибка подключения:", error)
        raise SystemExit(1) from error

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()