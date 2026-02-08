"""remove_foreign_key_from_refresh_tokens_and_sessions

Revision ID: 7fc95bc55d87
Revises: 0faf18a06ff2
Create Date: 2026-01-04 01:07:21.214061

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '7fc95bc55d87'
down_revision = '0faf18a06ff2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing foreign key constraints before dropping
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    
    # Get existing foreign keys for refresh_tokens
    refresh_tokens_fks = [fk['name'] for fk in inspector.get_foreign_keys('refresh_tokens')] if 'refresh_tokens' in inspector.get_table_names() else []
    
    # Get existing foreign keys for sessions
    sessions_fks = [fk['name'] for fk in inspector.get_foreign_keys('sessions')] if 'sessions' in inspector.get_table_names() else []
    
    # Remove foreign key constraints only if they exist
    if 'refresh_tokens_user_id_fkey' in refresh_tokens_fks:
        op.drop_constraint('refresh_tokens_user_id_fkey', 'refresh_tokens', type_='foreignkey')
    
    if 'sessions_user_id_fkey' in sessions_fks:
        op.drop_constraint('sessions_user_id_fkey', 'sessions', type_='foreignkey')
    # Note: Removed unrelated table drops and index changes


def downgrade() -> None:
    # Restore foreign key constraints
    op.create_foreign_key('sessions_user_id_fkey', 'sessions', 'users', ['user_id'], ['id'])
    op.create_foreign_key('refresh_tokens_user_id_fkey', 'refresh_tokens', 'users', ['user_id'], ['id'])
    # Note: Removed unrelated table recreations and column alterations










