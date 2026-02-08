"""add_iso_path_to_vcenters

Revision ID: 5020f65b7553
Revises: 009
Create Date: 2025-12-02 15:23:05.447213

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '5020f65b7553'
down_revision = '009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Eğer iso_path kolonu zaten varsa, migration'ı tekrar çalıştırma
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'vcenters' AND column_name = 'iso_path'
            );
            """
        )
    )
    if result.scalar():
        # Kolon zaten var, migration'ı idempotent hale getiriyoruz
        return
    
    # iso_path kolonunu ekle
    op.add_column('vcenters', sa.Column('iso_path', sa.String(), nullable=True))


def downgrade() -> None:
    connection = op.get_bind()
    
    # Eğer iso_path kolonu yoksa, downgrade'i atla
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'vcenters' AND column_name = 'iso_path'
            );
            """
        )
    )
    if not result.scalar():
        return
    
    # iso_path kolonunu kaldır
    op.drop_column('vcenters', 'iso_path')










