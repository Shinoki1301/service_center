# Сервисный центр по ремонту техники

Курсовой проект по дисциплине «Базы данных», предметная область № 17. Система хранит сведения о клиентах, технике, ремонтах, работах мастеров, запчастях и гарантийных обращениях.

## Состояние проекта

Реализованы модели данных, миграции, генерация демонстрационных данных, серверные расчёты и триггеры склада. Подготовлены запросы для проверки базы. Добавлены роли PostgreSQL, окно входа, смена пароля и блокировка сотрудников. Доступны рабочие места сотрудников, карточки клиентов, техники и деталей, ведение заказов от приёма до выдачи. На вкладке «Отчёты» доступны пять отчётов с экспортом CSV и XLSX в зависимости от роли. Кладовщику доступен импорт поставок из CSV. Резервное копирование в разработке.

## Окружение

Windows 11, Python 3.14.5, PostgreSQL 18.6, uv 0.11.16. Проверенные версии библиотек — SQLAlchemy 2.0.59, psycopg2-binary 2.9.13, Alembic 1.20.1, python-dotenv 1.2.5, Faker 40.83.0, openpyxl 3.1.5. Зависимости зафиксированы в uv.lock.

## Установка на чистом экземпляре

1. Установить PostgreSQL 18, Python 3.14 и uv. Клонировать репозиторий и перейти в его корневую папку. Выполнить `uv sync --locked`.
2. В psql под администратором PostgreSQL выполнить команды ниже. Если роль и база уже созданы, пропустить этот шаг.

```sql
SET password_encryption = 'scram-sha-256';
CREATE ROLE sc_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password sc_owner
CREATE DATABASE service_center OWNER sc_owner ENCODING 'UTF8';
```

3. В Bash скопировать пример командой `cp -n .env.example .env`. В локальном файле указать DB_HOST, DB_PORT, DB_NAME=service_center, DB_USER=sc_owner и DB_PASSWORD. Файл .env исключён из Git.
4. Только для новой базы из корня репозитория проверить доступ и создать схему до ревизии 007. Для уже заполненной базы 007 сразу перейти к шагу 6.

```bash
uv run python check_db.py
uv run alembic upgrade 007
uv run alembic current
```

5. Для демонстрации на пустой схеме версии 007 один раз выполнить `uv run python -m scripts.seed`. Проверить набор запросами из [scripts/check_seed.sql](scripts/check_seed.sql). Повторная загрузка в заполненные таблицы блокируется.

6. Применить оставшиеся ревизии и проверить состояние схемы.

```bash
uv run alembic upgrade head
uv run alembic current
uv run alembic check
```

7. Для ревизии 008 с демонстрационными данными выполнить `uv run python -m scripts.check_logic`. Контрольные операции автоматически откатываются. Для просмотра результатов функций в DataGrip использовать [scripts/check_logic.sql](scripts/check_logic.sql).

## Роли в проекте

Владелец sc_owner применяется для миграций и начальной загрузки. Генератор записывает в app_users логины admin_sc, receptionist, storekeeper и master_01 … master_20. Для демонстрации доступны admin_sc, receptionist, master_01 и storekeeper.

После шага 7 один раз выполнить `uv run python -m scripts.setup_roles` на отдельном учебном сервере localhost:5432 с базой service_center. Установщик запросит пароль postgres и новые пароли сотрудников. Запуск приложения — `uv run python main.py`. [Права и сценарии проверки](docs/06-access.md).

## Документация

- [Постановка задачи](docs/01-requirements.md)
- [Логическая модель](docs/02-logical-model.md)
- [ER-диаграмма и схема Crow’s Foot](docs/02-service-center.drawio)
- [Миграции и индексы](docs/03-migrations.md)
- [Тестовые данные и контрольные примеры](docs/04-test-data.md)
- [Серверные расчёты и триггеры](docs/05-business-logic.md)
- [Рабочие места и сценарий проверки](docs/07-workspace.md)
- [Отчёты и экспорт](docs/08-reports.md)
- [Импорт поставок из CSV](docs/09-stock-import.md)
