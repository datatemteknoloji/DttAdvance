"""add_grace_period_days_to_license

Revision ID: 20260202_151834
Revises: 20260202_134755
Create Date: 2026-02-02 15:18:34

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = '20260202_151834'
down_revision = '20260202_134755'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check if column already exists
    conn = op.get_bind()
    inspector = inspect(conn)
    
    if "licenses" not in inspector.get_table_names():
        # Table doesn't exist, skip
        return
    
    columns = [col['name'] for col in inspector.get_columns('licenses')]
    
    if 'grace_period_days' in columns:
        # Column already exists, skip
        return
    
    # Add grace_period_days column
    op.add_column('licenses', sa.Column('grace_period_days', sa.Integer(), nullable=False, server_default='30'))


def downgrade() -> None:
    # Check if column exists before dropping
    conn = op.get_bind()
    inspector = inspect(conn)
    
    if "licenses" not in inspector.get_table_names():
        return
    
    columns = [col['name'] for col in inspector.get_columns('licenses')]
    
    if 'grace_period_days' in columns:
        op.drop_column('licenses', 'grace_period_days')

