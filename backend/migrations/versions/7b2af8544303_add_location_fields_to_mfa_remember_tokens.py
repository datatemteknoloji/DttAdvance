"""Add location fields to mfa_remember_tokens table

Revision ID: 7b2af8544303
Revises: b7bc54f31bdb
Create Date: 2025-12-25 15:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '7b2af8544303'
down_revision = 'b7bc54f31bdb'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing columns
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Add columns only if table exists and columns don't exist
    if 'mfa_remember_tokens' in tables:
        columns = [col['name'] for col in inspector.get_columns('mfa_remember_tokens')]
        if 'country' not in columns:
            op.add_column('mfa_remember_tokens', sa.Column('country', sa.String(length=100), nullable=True))
        if 'city' not in columns:
            op.add_column('mfa_remember_tokens', sa.Column('city', sa.String(length=100), nullable=True))
        if 'country_code' not in columns:
            op.add_column('mfa_remember_tokens', sa.Column('country_code', sa.String(length=10), nullable=True))


def downgrade() -> None:
    # Remove location fields from mfa_remember_tokens table
    op.drop_column('mfa_remember_tokens', 'country_code')
    op.drop_column('mfa_remember_tokens', 'city')
    op.drop_column('mfa_remember_tokens', 'country')


