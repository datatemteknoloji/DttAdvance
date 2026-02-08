"""add_announcements_table

Revision ID: 013
Revises: 5020f65b7553
Create Date: 2025-12-14 15:19:05.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '013'
down_revision = '012'  # 012 en son migration, 5020f65b7553 farklı bir branch
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Eğer announcements tablosu zaten varsa, migration'ı tekrar çalıştırma
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = 'announcements'
            );
            """
        )
    )
    if result.scalar():
        # Tablo zaten var, migration'ı idempotent hale getiriyoruz
        return
    
    # announcements tablosunu oluştur
    op.create_table(
        'announcements',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.String(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_announcements_id'), 'announcements', ['id'], unique=False)


def downgrade() -> None:
    connection = op.get_bind()
    
    # Eğer announcements tablosu yoksa, downgrade'i atla
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = 'announcements'
            );
            """
        )
    )
    if not result.scalar():
        return
    
    # announcements tablosunu kaldır
    op.drop_index('ix_announcements_id', table_name='announcements')
    op.drop_table('announcements')

