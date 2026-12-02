"""repeat_repairs"""

from alembic import op
import sqlalchemy as sa

revision = '007'
down_revision = '006'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("repair_orders", sa.Column("source_warranty_id", sa.Integer()))
    op.create_foreign_key(
        "fk_order_source_warranty", "repair_orders", "warranties",
        ["source_warranty_id"], ["id"], ondelete="RESTRICT"
    )
    op.create_index("ix_repair_orders_source_warranty_id", "repair_orders", ["source_warranty_id"])


def downgrade():
    op.drop_index("ix_repair_orders_source_warranty_id", table_name="repair_orders")
    op.drop_constraint("fk_order_source_warranty", "repair_orders", type_="foreignkey")
    op.drop_column("repair_orders", "source_warranty_id")
