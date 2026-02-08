"""add_announcement_reads_table

Revision ID: 014
Revises: 013
Create Date: 2025-12-14 15:45:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '014'
down_revision = '013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Eğer announcement_reads tablosu zaten varsa, migration'ı tekrar çalıştırma
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = 'announcement_reads'
            );
            """
        )
    )
    if result.scalar():
        # Tablo zaten var, migration'ı idempotent hale getiriyoruz
        return
    
    # announcement_reads tablosunu oluştur
    op.create_table(
        'announcement_reads',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('announcement_id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['announcement_id'], ['announcements.id'], ondelete='CASCADE')
    )
    op.create_index(op.f('ix_announcement_reads_id'), 'announcement_reads', ['id'], unique=False)
    op.create_index('ix_announcement_reads_announcement_username', 'announcement_reads', ['announcement_id', 'username'], unique=True)


def downgrade() -> None:
    connection = op.get_bind()
    
    # Eğer announcement_reads tablosu yoksa, downgrade'i atla
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = 'announcement_reads'
            );
            """
        )
    )
    if not result.scalar():
        return
    
    # announcement_reads tablosunu kaldır
    op.drop_index('ix_announcement_reads_announcement_username', table_name='announcement_reads')
    op.drop_index(op.f('ix_announcement_reads_id'), table_name='announcement_reads')
    op.drop_table('announcement_reads')





