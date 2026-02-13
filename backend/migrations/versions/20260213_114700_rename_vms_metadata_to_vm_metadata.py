"""rename_vms_metadata_to_vm_metadata

Revision ID: 20260213_114700
Revises: 20260211_180600
Create Date: 2026-02-13 11:47:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20260213_114700'
down_revision = '20260211_180600'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if vms table exists
    table_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'vms'
            );
        """)
    )
    
    if not table_check.scalar():
        # Table doesn't exist, skip migration
        return
    
    # Check if metadata column exists
    column_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'vms'
                AND column_name = 'metadata'
            );
        """)
    )
    
    if not column_check.scalar():
        # Column doesn't exist, skip migration
        return
    
    # Check if vm_metadata column already exists
    vm_metadata_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'vms'
                AND column_name = 'vm_metadata'
            );
        """)
    )
    
    if vm_metadata_check.scalar():
        # vm_metadata already exists, skip migration
        return
    
    # Rename metadata column to vm_metadata
    op.execute("ALTER TABLE vms RENAME COLUMN metadata TO vm_metadata")


def downgrade() -> None:
    connection = op.get_bind()
    
    # Check if vms table exists
    table_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'vms'
            );
        """)
    )
    
    if not table_check.scalar():
        return
    
    # Check if vm_metadata column exists
    column_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'vms'
                AND column_name = 'vm_metadata'
            );
        """)
    )
    
    if not column_check.scalar():
        return
    
    # Check if metadata column already exists
    metadata_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'vms'
                AND column_name = 'metadata'
            );
        """)
    )
    
    if metadata_check.scalar():
        # metadata already exists, skip migration
        return
    
    # Rename vm_metadata column back to metadata
    op.execute("ALTER TABLE vms RENAME COLUMN vm_metadata TO metadata")

