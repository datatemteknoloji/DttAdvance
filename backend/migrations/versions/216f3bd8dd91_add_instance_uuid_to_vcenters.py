"""add_instance_uuid_to_vcenters

Revision ID: 216f3bd8dd91
Revises: 4596771dcd4e
Create Date: 2026-01-20 21:18:26.257971

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '216f3bd8dd91'
down_revision = '4596771dcd4e'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add instance_uuid column to vcenters table (only if it doesn't exist)
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Check if table exists
    if 'vcenters' not in tables:
        # Table doesn't exist, skip migration
        return
    
    columns = [col['name'] for col in inspector.get_columns('vcenters')]
    
    if 'instance_uuid' not in columns:
        try:
            op.add_column('vcenters', sa.Column('instance_uuid', sa.String(), nullable=True))
            # Add index on instance_uuid for faster lookups
            op.create_index('ix_vcenters_instance_uuid', 'vcenters', ['instance_uuid'], unique=False)
        except Exception:
            pass  # Column or index might already exist


def downgrade() -> None:
    # Remove instance_uuid column and index from vcenters table
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    indexes = [idx['name'] for idx in inspector.get_indexes('vcenters')]
    
    if 'ix_vcenters_instance_uuid' in indexes:
        op.drop_index('ix_vcenters_instance_uuid', table_name='vcenters')
    
    columns = [col['name'] for col in inspector.get_columns('vcenters')]
    if 'instance_uuid' in columns:
        op.drop_column('vcenters', 'instance_uuid')
