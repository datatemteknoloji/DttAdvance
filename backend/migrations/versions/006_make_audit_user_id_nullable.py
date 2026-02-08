"""Make audit_logs user_id nullable for AD users

Revision ID: 006
Revises: 005
Create Date: 2025-11-27 14:50:00.000000
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '006'
down_revision = '005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Make user_id nullable in audit_logs table
    # This allows AD users (who don't exist in users table) to have audit logs
    # First drop the foreign key constraint
    op.drop_constraint('audit_logs_user_id_fkey', 'audit_logs', type_='foreignkey')
    # Then alter the column to be nullable
    op.alter_column('audit_logs', 'user_id',
                    existing_type=sa.Integer(),
                    nullable=True)
    # Re-add the foreign key constraint (it will allow NULL values)
    op.create_foreign_key('audit_logs_user_id_fkey', 'audit_logs', 'users', ['user_id'], ['id'])


def downgrade() -> None:
    # Revert user_id to not nullable
    # First, set NULL values to a default user (e.g., 1) if any exist
    op.execute("UPDATE audit_logs SET user_id = 1 WHERE user_id IS NULL")
    # Drop the foreign key constraint
    op.drop_constraint('audit_logs_user_id_fkey', 'audit_logs', type_='foreignkey')
    # Alter the column to be not nullable
    op.alter_column('audit_logs', 'user_id',
                    existing_type=sa.Integer(),
                    nullable=False)
    # Re-add the foreign key constraint
    op.create_foreign_key('audit_logs_user_id_fkey', 'audit_logs', 'users', ['user_id'], ['id'])

