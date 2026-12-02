"""initial_statuses"""

from alembic import op
import sqlalchemy as sa

revision = '003'
down_revision = '002'
branch_labels = None
depends_on = None

NAMES = [
    "Принят", "Диагностика", "Ожидает согласования", "Согласован",
    "Ожидает запчастей", "В ремонте", "Готов к выдаче", "Выдан", "Отменён"
]
statuses = sa.table("order_statuses", sa.column("name", sa.String(60)))


def upgrade():
    op.bulk_insert(statuses, [{"name": name} for name in NAMES])


def downgrade():
    op.execute(statuses.delete().where(statuses.c.name.in_(NAMES)))
