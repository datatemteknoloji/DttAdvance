"""add_snapshot_permission_to_host_permissions

Revision ID: deafaf6cfb30
Revises: 2f4b2e1df3a8
Create Date: 2026-01-27 12:42:17.172643

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'deafaf6cfb30'
down_revision = '2f4b2e1df3a8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if tables exist
    from sqlalchemy import inspect
    inspector = inspect(connection)
    tables = inspector.get_table_names()
    
    # Add snapshot_permission column to ad_user_host_permissions table
    if 'ad_user_host_permissions' in tables:
        columns = [col['name'] for col in inspector.get_columns('ad_user_host_permissions')]
        if 'snapshot_permission' not in columns:
            try:
                op.add_column('ad_user_host_permissions', 
                    sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false')
                )
            except Exception:
                pass  # Column might already exist
    
    # Add snapshot_permission column to ad_group_host_permissions table
    if 'ad_group_host_permissions' in tables:
        columns = [col['name'] for col in inspector.get_columns('ad_group_host_permissions')]
        if 'snapshot_permission' not in columns:
            try:
                op.add_column('ad_group_host_permissions', 
                    sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false')
                )
            except Exception:
                pass  # Column might already exist
    
    # Add snapshot_permission column to user_host_permissions table
    if 'user_host_permissions' in tables:
        columns = [col['name'] for col in inspector.get_columns('user_host_permissions')]
        if 'snapshot_permission' not in columns:
            try:
                op.add_column('user_host_permissions', 
                    sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false')
                )
            except Exception:
                pass  # Column might already exist


def downgrade() -> None:
    connection = op.get_bind()
    
    # Check if tables exist
    from sqlalchemy import inspect
    inspector = inspect(connection)
    tables = inspector.get_table_names()
    
    # Remove snapshot_permission column from user_host_permissions table
    if 'user_host_permissions' in tables:
        try:
            op.drop_column('user_host_permissions', 'snapshot_permission')
        except Exception:
            pass  # Column might not exist
    
    # Remove snapshot_permission column from ad_group_host_permissions table
    if 'ad_group_host_permissions' in tables:
        try:
            op.drop_column('ad_group_host_permissions', 'snapshot_permission')
        except Exception:
            pass  # Column might not exist
    
    # Remove snapshot_permission column from ad_user_host_permissions table
    if 'ad_user_host_permissions' in tables:
        try:
            op.drop_column('ad_user_host_permissions', 'snapshot_permission')
        except Exception:
            pass  # Column might not exist










