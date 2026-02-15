"""ensure_ad_user_and_group_host_permissions_tables

Revision ID: 686e4856bf6a
Revises: 20260213_114700
Create Date: 2026-02-13 11:43:46.560699

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '686e4856bf6a'
down_revision = '20260213_114700'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if ad_user_host_permissions table exists
    table_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'ad_user_host_permissions'
            );
        """)
    )
    
    if not table_check.scalar():
        # Check if ad_users table exists (required for foreign key)
        ad_users_check = connection.execute(
            sa.text("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public'
                    AND table_name = 'ad_users'
                );
            """)
        )
        
        if ad_users_check.scalar():
            # Create ad_user_host_permissions table
            op.create_table(
                'ad_user_host_permissions',
                sa.Column('id', sa.Integer(), nullable=False),
                sa.Column('ad_user_id', sa.Integer(), nullable=False),
                sa.Column('console_permission', sa.Boolean(), nullable=False, server_default='true'),
                sa.Column('power_permission', sa.Boolean(), nullable=False, server_default='false'),
                sa.Column('iso_permission', sa.Boolean(), nullable=False, server_default='false'),
                sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false'),
                sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
                sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
                sa.PrimaryKeyConstraint('id')
            )
            op.create_index('ix_ad_user_host_permissions_id', 'ad_user_host_permissions', ['id'])
            op.create_index('ix_ad_user_host_permissions_ad_user_id', 'ad_user_host_permissions', ['ad_user_id'], unique=True)
            
            # Create foreign key if ad_users table exists
            try:
                op.create_foreign_key(
                    'fk_ad_user_host_permissions_ad_user_id',
                    'ad_user_host_permissions',
                    'ad_users',
                    ['ad_user_id'],
                    ['id'],
                    ondelete='CASCADE'
                )
            except Exception:
                pass  # Foreign key might already exist
    
    # Check if ad_group_host_permissions table exists
    table_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'ad_group_host_permissions'
            );
        """)
    )
    
    if not table_check.scalar():
        # Check if ad_groups table exists (required for foreign key)
        ad_groups_check = connection.execute(
            sa.text("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public'
                    AND table_name = 'ad_groups'
                );
            """)
        )
        
        if ad_groups_check.scalar():
            # Create ad_group_host_permissions table
            op.create_table(
                'ad_group_host_permissions',
                sa.Column('id', sa.Integer(), nullable=False),
                sa.Column('ad_group_id', sa.Integer(), nullable=False),
                sa.Column('console_permission', sa.Boolean(), nullable=False, server_default='true'),
                sa.Column('power_permission', sa.Boolean(), nullable=False, server_default='false'),
                sa.Column('iso_permission', sa.Boolean(), nullable=False, server_default='false'),
                sa.Column('snapshot_permission', sa.Boolean(), nullable=False, server_default='false'),
                sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
                sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
                sa.PrimaryKeyConstraint('id')
            )
            op.create_index('ix_ad_group_host_permissions_id', 'ad_group_host_permissions', ['id'])
            op.create_index('ix_ad_group_host_permissions_ad_group_id', 'ad_group_host_permissions', ['ad_group_id'], unique=True)
            
            # Create foreign key if ad_groups table exists
            try:
                op.create_foreign_key(
                    'fk_ad_group_host_permissions_ad_group_id',
                    'ad_group_host_permissions',
                    'ad_groups',
                    ['ad_group_id'],
                    ['id'],
                    ondelete='CASCADE'
                )
            except Exception:
                pass  # Foreign key might already exist


def downgrade() -> None:
    # Drop foreign keys
    try:
        op.drop_constraint('fk_ad_group_host_permissions_ad_group_id', 'ad_group_host_permissions', type_='foreignkey')
    except Exception:
        pass
    
    try:
        op.drop_constraint('fk_ad_user_host_permissions_ad_user_id', 'ad_user_host_permissions', type_='foreignkey')
    except Exception:
        pass
    
    # Drop indexes
    try:
        op.drop_index('ix_ad_group_host_permissions_ad_group_id', table_name='ad_group_host_permissions')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_ad_group_host_permissions_id', table_name='ad_group_host_permissions')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_ad_user_host_permissions_ad_user_id', table_name='ad_user_host_permissions')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_ad_user_host_permissions_id', table_name='ad_user_host_permissions')
    except Exception:
        pass
    
    # Drop tables
    try:
        op.drop_table('ad_group_host_permissions')
    except Exception:
        pass
    
    try:
        op.drop_table('ad_user_host_permissions')
    except Exception:
        pass
