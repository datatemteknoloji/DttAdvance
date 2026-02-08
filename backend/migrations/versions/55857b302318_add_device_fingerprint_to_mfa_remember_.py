"""add_device_fingerprint_to_mfa_remember_tokens

Revision ID: 55857b302318
Revises: 7b2af8544303
Create Date: 2025-12-26 11:38:25.675371

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '55857b302318'
down_revision = '7b2af8544303'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing columns
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Add column only if table exists and column doesn't exist
    if 'mfa_remember_tokens' in tables:
        columns = [col['name'] for col in inspector.get_columns('mfa_remember_tokens')]
        if 'device_fingerprint' not in columns:
            op.add_column('mfa_remember_tokens', sa.Column('device_fingerprint', sa.String(length=64), nullable=True))


def downgrade() -> None:
    # Remove device_fingerprint column from mfa_remember_tokens table
    op.drop_column('mfa_remember_tokens', 'device_fingerprint')










