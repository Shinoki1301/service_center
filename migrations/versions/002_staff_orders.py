"""staff_orders"""

from alembic import op
import sqlalchemy as sa

revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('masters',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('full_name', sa.String(length=150), nullable=False),
        sa.Column('phone', sa.String(length=25), nullable=False),
        sa.Column('hired_on', sa.Date(), nullable=False),
        sa.Column('specialization', sa.String(length=120), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('app_users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('login', sa.String(length=63), nullable=False),
        sa.Column('master_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['master_id'], ['masters.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('login'),
        sa.UniqueConstraint('master_id')
    )
    op.create_table('order_statuses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name')
    )
    op.create_table('repair_orders',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_number', sa.String(length=30), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=False),
        sa.Column('responsible_master_id', sa.Integer(), nullable=True),
        sa.Column('received_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('planned_issue_date', sa.Date(), nullable=True),
        sa.Column('issued_at', sa.DateTime(), nullable=True),
        sa.Column('problem_description', sa.Text(), nullable=False),
        sa.Column('estimated_cost', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('agreed_cost', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('agreed_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint('(agreed_cost IS NULL) = (agreed_at IS NULL)'),
        sa.CheckConstraint('agreed_at >= received_at'),
        sa.CheckConstraint('agreed_cost >= 0'),
        sa.CheckConstraint('estimated_cost >= 0'),
        sa.CheckConstraint('issued_at >= agreed_at'),
        sa.CheckConstraint('issued_at >= received_at'),
        sa.CheckConstraint('planned_issue_date >= CAST(received_at AS DATE)'),
        sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['responsible_master_id'], ['masters.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('order_number')
    )
    op.create_index(op.f('ix_repair_orders_device_id'), 'repair_orders', ['device_id'], unique=False)
    op.create_index(op.f('ix_repair_orders_issued_at'), 'repair_orders', ['issued_at'], unique=False)
    op.create_index(op.f('ix_repair_orders_received_at'), 'repair_orders', ['received_at'], unique=False)
    op.create_index(op.f('ix_repair_orders_responsible_master_id'), 'repair_orders', ['responsible_master_id'], unique=False)
    op.create_table('status_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('status_id', sa.Integer(), nullable=False),
        sa.Column('changed_by', sa.Integer(), nullable=False),
        sa.Column('changed_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['changed_by'], ['app_users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['order_id'], ['repair_orders.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['status_id'], ['order_statuses.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_history_order_time', 'status_history', ['order_id', 'changed_at', 'id'], unique=False)
    op.create_index(op.f('ix_status_history_changed_by'), 'status_history', ['changed_by'], unique=False)
    op.create_index(op.f('ix_status_history_status_id'), 'status_history', ['status_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_status_history_status_id'), table_name='status_history')
    op.drop_index(op.f('ix_status_history_changed_by'), table_name='status_history')
    op.drop_index('ix_history_order_time', table_name='status_history')
    op.drop_table('status_history')
    op.drop_index(op.f('ix_repair_orders_responsible_master_id'), table_name='repair_orders')
    op.drop_index(op.f('ix_repair_orders_received_at'), table_name='repair_orders')
    op.drop_index(op.f('ix_repair_orders_issued_at'), table_name='repair_orders')
    op.drop_index(op.f('ix_repair_orders_device_id'), table_name='repair_orders')
    op.drop_table('repair_orders')
    op.drop_table('order_statuses')
    op.drop_table('app_users')
    op.drop_table('masters')
