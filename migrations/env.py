from alembic import context

from app.database.connection import create_database_engine, get_database_url
from app.database.models import Base


def run_migrations():
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=get_database_url(),
        target_metadata=Base.metadata,
        literal_binds=True
    )
    run_migrations()
else:
    engine = create_database_engine()
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            run_migrations()
    finally:
        engine.dispose()
