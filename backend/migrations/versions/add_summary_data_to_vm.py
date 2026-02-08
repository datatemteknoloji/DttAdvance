"""add_summary_data_to_vm

Revision ID: add_summary_data_to_vm
Revises: 6312470c44d1
Create Date: 2025-01-XX XX:XX:XX.XXXXXX

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_summary_data_to_vm'
down_revision = '3e2a2dae5b35'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing columns
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Add columns only if table exists and columns don't exist
    if 'vms' in tables:
        columns = [col['name'] for col in inspector.get_columns('vms')]
        if 'summary_data' not in columns:
            op.add_column('vms', sa.Column('summary_data', postgresql.JSON(astext_type=sa.Text()), nullable=True))
        if 'summary_data_generated_at' not in columns:
            op.add_column('vms', sa.Column('summary_data_generated_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # Remove columns
    op.drop_column('vms', 'summary_data_generated_at')
    op.drop_column('vms', 'summary_data')

