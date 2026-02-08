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
    # Add snapshot_permission column to ad_user_host_permissions table
    op.add_column('ad_user_host_permissions', 
        sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false')
    )
    
    # Add snapshot_permission column to ad_group_host_permissions table
    op.add_column('ad_group_host_permissions', 
        sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false')
    )
    
    # Add snapshot_permission column to user_host_permissions table
    op.add_column('user_host_permissions', 
        sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false')
    )


def downgrade() -> None:
    # Remove snapshot_permission column from user_host_permissions table
    op.drop_column('user_host_permissions', 'snapshot_permission')
    
    # Remove snapshot_permission column from ad_group_host_permissions table
    op.drop_column('ad_group_host_permissions', 'snapshot_permission')
    
    # Remove snapshot_permission column from ad_user_host_permissions table
    op.drop_column('ad_user_host_permissions', 'snapshot_permission')










