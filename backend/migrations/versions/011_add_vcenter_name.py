"""add vcenter_name field

Revision ID: 011
Revises: 010
Create Date: 2025-12-05 12:42:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '011'
down_revision = '010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add vcenter_name column to vcenters table (only if it doesn't exist)
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    columns = [col['name'] for col in inspector.get_columns('vcenters')]
    
    if 'vcenter_name' not in columns:
        op.add_column('vcenters', sa.Column('vcenter_name', sa.String(), nullable=True))


def downgrade() -> None:
    # Remove vcenter_name column from vcenters table
    op.drop_column('vcenters', 'vcenter_name')


