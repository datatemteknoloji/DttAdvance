"""add iso_mounted columns to vms table

Revision ID: 010_add_iso_mounted_to_vms
Revises: 009_add_host_target_tables
Create Date: 2025-01-XX
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "010"
down_revision = "5020f65b7553"  # ISO path migration'dan sonra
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
                WHERE table_name = 'vms' AND column_name = 'iso_mounted'
            );
            """
        )
    )
    column_exists = result.scalar()
    
    if not column_exists:
        # iso_mounted kolonu ekle
        try:
            op.add_column('vms', sa.Column('iso_mounted', sa.Boolean(), nullable=False, server_default='false'))
            op.add_column('vms', sa.Column('iso_mounted_path', sa.String(), nullable=True))
            op.add_column('vms', sa.Column('iso_mounted_last_check', sa.DateTime(timezone=True), nullable=True))
        except Exception:
            pass  # Columns might already exist


def downgrade() -> None:
    # Kolonları kaldır
    op.drop_column('vms', 'iso_mounted_last_check')
    op.drop_column('vms', 'iso_mounted_path')
    op.drop_column('vms', 'iso_mounted')

