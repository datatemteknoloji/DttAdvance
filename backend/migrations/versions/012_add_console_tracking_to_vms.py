"""add console tracking fields to vms table

Revision ID: 012
Revises: 011
Create Date: 2025-12-XX
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '012'
down_revision = '011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if table exists
    table_check = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'vms'
            );
            """
        )
    )
    if not table_check.scalar():
        # Table doesn't exist, skip migration
        return
    
    # Eğer kolonlar zaten varsa, migration'ı tekrar çalıştırma
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'vms' AND column_name = 'last_console_user_id'
            );
            """
        )
    )
    column_exists = result.scalar()
    
    if not column_exists:
        # last_console_user_id kolonu ekle
        try:
            op.add_column('vms', sa.Column('last_console_user_id', sa.Integer(), nullable=True))
        except Exception:
            return  # Column might already exist
        
        # Create foreign key only if users table exists
        users_check = connection.execute(
            sa.text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public'
                    AND table_name = 'users'
                );
                """
            )
        )
        if users_check.scalar():
            try:
                op.create_foreign_key(
                    'fk_vms_last_console_user_id',
                    'vms',
                    'users',
                    ['last_console_user_id'],
                    ['id']
                )
            except Exception:
                pass  # Foreign key might already exist
        
        # last_console_access_time kolonu ekle
        try:
            op.add_column('vms', sa.Column('last_console_access_time', sa.DateTime(timezone=True), nullable=True))
        except Exception:
            pass  # Column might already exist


def downgrade() -> None:
    # Foreign key'i kaldır
    op.drop_constraint('fk_vms_last_console_user_id', 'vms', type_='foreignkey')
    
    # Kolonları kaldır
    op.drop_column('vms', 'last_console_access_time')
    op.drop_column('vms', 'last_console_user_id')


