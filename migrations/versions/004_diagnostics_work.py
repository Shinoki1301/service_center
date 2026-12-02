"""diagnostics_work"""

from alembic import op
import sqlalchemy as sa

revision = '004'
down_revision = '003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('faults',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name')
    )
    op.create_table('order_faults',
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('fault_id', sa.Integer(), nullable=False),
        sa.Column('diagnosis_note', sa.Text(), nullable=True),
        sa.Column('confirmed', sa.Boolean(), server_default='false', nullable=False),
        sa.ForeignKeyConstraint(['fault_id'], ['faults.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['order_id'], ['repair_orders.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('order_id', 'fault_id')
    )
    op.create_index(op.f('ix_order_faults_fault_id'), 'order_faults', ['fault_id'], unique=False)
    op.create_table('services',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('base_price', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('standard_minutes', sa.Integer(), nullable=False),
        sa.CheckConstraint('base_price >= 0'),
        sa.CheckConstraint('standard_minutes > 0'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('performed_works',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('service_id', sa.Integer(), nullable=False),
        sa.Column('master_id', sa.Integer(), nullable=False),
        sa.Column('started_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('actual_cost', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.CheckConstraint('actual_cost >= 0'),
        sa.CheckConstraint('finished_at >= started_at'),
        sa.ForeignKeyConstraint(['master_id'], ['masters.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['order_id'], ['repair_orders.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['service_id'], ['services.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_performed_works_finished_at'), 'performed_works', ['finished_at'], unique=False)
    op.create_index(op.f('ix_performed_works_master_id'), 'performed_works', ['master_id'], unique=False)
    op.create_index(op.f('ix_performed_works_order_id'), 'performed_works', ['order_id'], unique=False)
    op.create_index(op.f('ix_performed_works_service_id'), 'performed_works', ['service_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_performed_works_service_id'), table_name='performed_works')
    op.drop_index(op.f('ix_performed_works_order_id'), table_name='performed_works')
    op.drop_index(op.f('ix_performed_works_master_id'), table_name='performed_works')
    op.drop_index(op.f('ix_performed_works_finished_at'), table_name='performed_works')
    op.drop_table('performed_works')
    op.drop_table('services')
    op.drop_index(op.f('ix_order_faults_fault_id'), table_name='order_faults')
    op.drop_table('order_faults')
    op.drop_table('faults')
