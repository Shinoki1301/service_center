"""inventory"""

from alembic import op
import sqlalchemy as sa

revision = '005'
down_revision = '004'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('parts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('sku', sa.String(length=60), nullable=False),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('purchase_price', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint('purchase_price >= 0'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('sku')
    )
    op.create_index(op.f('ix_parts_name'), 'parts', ['name'], unique=False)
    op.create_table('part_stock',
        sa.Column('part_id', sa.Integer(), nullable=False),
        sa.Column('quantity', sa.Integer(), server_default='0', nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('quantity >= 0'),
        sa.ForeignKeyConstraint(['part_id'], ['parts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('part_id')
    )
    op.create_table('part_reservations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('part_id', sa.Integer(), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('reserved_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('status', sa.String(length=12), server_default='active', nullable=False),
        sa.CheckConstraint("status IN ('active', 'used', 'cancelled')"),
        sa.CheckConstraint('quantity > 0'),
        sa.ForeignKeyConstraint(['order_id'], ['repair_orders.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['part_id'], ['parts.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_part_reservations_order_id'), 'part_reservations', ['order_id'], unique=False)
    op.create_index('ix_reservation_part_status', 'part_reservations', ['part_id', 'status'], unique=False)
    op.create_table('used_parts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('part_id', sa.Integer(), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit_price', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('used_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('quantity > 0'),
        sa.CheckConstraint('unit_price >= 0'),
        sa.ForeignKeyConstraint(['order_id'], ['repair_orders.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['part_id'], ['parts.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_used_parts_order_id'), 'used_parts', ['order_id'], unique=False)
    op.create_index(op.f('ix_used_parts_part_id'), 'used_parts', ['part_id'], unique=False)
    op.create_index(op.f('ix_used_parts_used_at'), 'used_parts', ['used_at'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_used_parts_used_at'), table_name='used_parts')
    op.drop_index(op.f('ix_used_parts_part_id'), table_name='used_parts')
    op.drop_index(op.f('ix_used_parts_order_id'), table_name='used_parts')
    op.drop_table('used_parts')
    op.drop_index('ix_reservation_part_status', table_name='part_reservations')
    op.drop_index(op.f('ix_part_reservations_order_id'), table_name='part_reservations')
    op.drop_table('part_reservations')
    op.drop_table('part_stock')
    op.drop_index(op.f('ix_parts_name'), table_name='parts')
    op.drop_table('parts')
