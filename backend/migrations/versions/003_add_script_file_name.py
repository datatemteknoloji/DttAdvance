"""Add file_name to ansible scripts

Revision ID: 003
Revises: 002
Create Date: 2025-11-25 00:30:00.000000
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '003'
down_revision = '002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    # Check if column already exists
    result = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns 
            WHERE table_name = 'ansible_scripts' AND column_name = 'file_name'
        );
    """))
    if result.scalar():
        # Column already exists, skip migration
        return
    
    op.add_column(
        'ansible_scripts',
        sa.Column('file_name', sa.String(), nullable=True),
    )
    op.create_unique_constraint(
        'uq_ansible_scripts_file_name',
        'ansible_scripts',
        ['file_name'],
    )


def downgrade() -> None:
    op.drop_constraint('uq_ansible_scripts_file_name', 'ansible_scripts', type_='unique')
    op.drop_column('ansible_scripts', 'file_name')







