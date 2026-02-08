"""Add script_type to ansible scripts

Revision ID: 002
Revises: 001
Create Date: 2025-11-25 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    # Check if column already exists
    result = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns 
            WHERE table_name = 'ansible_scripts' AND column_name = 'script_type'
        );
    """))
    if result.scalar():
        # Column already exists, skip migration
        return
    
    op.add_column(
        'ansible_scripts',
        sa.Column('script_type', sa.String(), nullable=True, server_default='playbook'),
    )
    connection.execute(sa.text("UPDATE ansible_scripts SET script_type = 'playbook' WHERE script_type IS NULL"))
    op.alter_column(
        'ansible_scripts',
        'script_type',
        existing_type=sa.String(),
        nullable=False,
        server_default='playbook',
    )


def downgrade() -> None:
    op.drop_column('ansible_scripts', 'script_type')







