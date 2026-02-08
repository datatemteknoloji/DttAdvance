"""Add token_blacklist table for logout functionality

Revision ID: add_token_blacklist
Revises: 
Create Date: 2025-01-04 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_token_blacklist'
down_revision = 'update_email_prefs_sys'  # Latest migration
branch_labels = None
depends_on = None


def upgrade():
    # Check existing tables
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Create table only if it doesn't exist
    if 'token_blacklist' not in tables:
        op.create_table(
            'token_blacklist',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('token_hash', sa.String(length=64), nullable=False),
            sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('blacklisted_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        
        # Create indexes (only if table was created)
        op.create_index('ix_token_blacklist_id', 'token_blacklist', ['id'])
        op.create_index('ix_token_blacklist_token_hash', 'token_blacklist', ['token_hash'])
        op.create_index('ix_token_blacklist_expires_at', 'token_blacklist', ['expires_at'])
        op.create_index('ix_token_blacklist_hash_expires', 'token_blacklist', ['token_hash', 'expires_at'])
    else:
        # Table exists, check if indexes exist
        indexes = [idx['name'] for idx in inspector.get_indexes('token_blacklist')]
        if 'ix_token_blacklist_id' not in indexes:
            op.create_index('ix_token_blacklist_id', 'token_blacklist', ['id'])
        if 'ix_token_blacklist_token_hash' not in indexes:
            op.create_index('ix_token_blacklist_token_hash', 'token_blacklist', ['token_hash'])
        if 'ix_token_blacklist_expires_at' not in indexes:
            op.create_index('ix_token_blacklist_expires_at', 'token_blacklist', ['expires_at'])
        if 'ix_token_blacklist_hash_expires' not in indexes:
            op.create_index('ix_token_blacklist_hash_expires', 'token_blacklist', ['token_hash', 'expires_at'])


def downgrade():
    # Drop indexes
    op.drop_index('ix_token_blacklist_hash_expires', table_name='token_blacklist')
    op.drop_index('ix_token_blacklist_expires_at', table_name='token_blacklist')
    op.drop_index('ix_token_blacklist_token_hash', table_name='token_blacklist')
    op.drop_index('ix_token_blacklist_id', table_name='token_blacklist')
    
    # Drop table
    op.drop_table('token_blacklist')

