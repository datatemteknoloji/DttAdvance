"""make script_id nullable in ansible_executions

Revision ID: 004_make_script_id_nullable
Revises: 003_add_script_file_name
Create Date: 2024-01-01 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '004'
down_revision = '003'
branch_labels = None
depends_on = None


def upgrade():
    # Make script_id nullable in ansible_executions table
    op.alter_column('ansible_executions', 'script_id',
                    existing_type=sa.Integer(),
                    nullable=True)


def downgrade():
    # Revert script_id to NOT NULL (but this might fail if there are NULL values)
    op.alter_column('ansible_executions', 'script_id',
                    existing_type=sa.Integer(),
                    nullable=False)

