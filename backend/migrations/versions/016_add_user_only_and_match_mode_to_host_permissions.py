"""add user_only and match_mode to host permissions

Revision ID: 016
Revises: 015
Create Date: 2025-01-XX

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '016'
down_revision = '015'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    
    # Check if table exists - if not, skip entire migration
    # This migration adds columns to ad_user_host_permissions table
    # If the table doesn't exist yet, it will be created by a later migration
    # So we should skip this migration if the table doesn't exist
    try:
        # Use raw SQL to check table existence (more reliable in Alembic context)
        result = connection.execute(sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables 
                WHERE table_schema = 'public'
                AND table_name = 'ad_user_host_permissions'
            );
        """))
        table_exists = result.scalar()
        if not table_exists:
            # Table doesn't exist, skip entire migration
            # Early return to prevent any column operations
            return
    except Exception:
        # If check fails, assume table doesn't exist and skip migration
        return
    
    # If we reach here, table exists - check if columns already exist
    try:
        result = connection.execute(sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns 
                WHERE table_schema = 'public'
                AND table_name = 'ad_user_host_permissions' 
                AND column_name = 'user_only'
            );
        """))
        if result.scalar():
            # Columns already exist, skip migration
            return
    except Exception:
        # If check fails, assume table doesn't exist and skip migration
        return
    
    # Create match_mode enum type if it doesn't exist
    try:
        enum_check = connection.execute(sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_type 
                WHERE typname = 'matchmode'
            );
        """))
        if not enum_check.scalar():
            op.execute("CREATE TYPE matchmode AS ENUM ('any', 'all')")
    except Exception:
        # Enum might already exist, continue
        pass
    
    # Add user_only column to ad_user_host_permissions
    # Table exists check already done above, but wrap in try-except for safety
    try:
        op.add_column(
            'ad_user_host_permissions',
            sa.Column('user_only', sa.Boolean(), nullable=False, server_default='false')
        )
    except Exception:
        # Column might already exist or table doesn't exist, skip
        return
    
    # Add match_mode column to ad_user_host_permissions
    try:
        op.add_column(
            'ad_user_host_permissions',
            sa.Column('match_mode', postgresql.ENUM('any', 'all', name='matchmode', create_type=False), nullable=False, server_default='any')
        )
    except Exception:
        # Column might already exist or table doesn't exist, skip
        pass


def downgrade():
    # Remove columns
    op.drop_column('ad_user_host_permissions', 'match_mode')
    op.drop_column('ad_user_host_permissions', 'user_only')
    
    # Drop enum type
    op.execute('DROP TYPE IF EXISTS matchmode')
