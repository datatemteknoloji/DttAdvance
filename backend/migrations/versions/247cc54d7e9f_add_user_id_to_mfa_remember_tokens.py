"""add_user_id_to_mfa_remember_tokens

Revision ID: 247cc54d7e9f
Revises: 01601a9b7cc6
Create Date: 2026-01-23 22:50:36.923371

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '247cc54d7e9f'
down_revision = '01601a9b7cc6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if table exists
    table_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'mfa_remember_tokens'
            );
        """)
    )
    if not table_check.scalar():
        # Table doesn't exist, skip migration
        return
    
    # Check if user_id column already exists
    column_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'mfa_remember_tokens'
                AND column_name = 'user_id'
            );
        """)
    )
    if column_check.scalar():
        # Column already exists, skip migration
        return
    
    # Add user_id column to mfa_remember_tokens for local users
    op.add_column('mfa_remember_tokens', sa.Column('user_id', sa.Integer(), nullable=True))
    
    # Make ad_user_id nullable (for local users)
    try:
        op.alter_column('mfa_remember_tokens', 'ad_user_id',
                   existing_type=sa.INTEGER(),
                   nullable=True)
    except Exception:
        pass  # Column might already be nullable
    
    # Drop old index if exists
    try:
        op.drop_index('ix_mfa_remember_tokens_user_hash', table_name='mfa_remember_tokens')
    except Exception:
        pass  # Index might not exist
    
    # Create new indexes
    try:
        op.create_index('ix_mfa_remember_tokens_user_hash', 'mfa_remember_tokens', ['user_id', 'token_hash'], unique=False)
    except Exception:
        pass  # Index might already exist
    
    try:
        op.create_index('ix_mfa_remember_tokens_ad_user_hash', 'mfa_remember_tokens', ['ad_user_id', 'token_hash'], unique=False)
    except Exception:
        pass  # Index might already exist
    
    try:
        op.create_index(op.f('ix_mfa_remember_tokens_user_id'), 'mfa_remember_tokens', ['user_id'], unique=False)
    except Exception:
        pass  # Index might already exist
    
    # Add foreign key for user_id
    try:
        op.create_foreign_key('mfa_remember_tokens_user_id_fkey', 'mfa_remember_tokens', 'users', ['user_id'], ['id'], ondelete='CASCADE')
    except Exception:
        pass  # Foreign key might already exist


def downgrade() -> None:
    # Drop foreign key
    op.drop_constraint('mfa_remember_tokens_user_id_fkey', 'mfa_remember_tokens', type_='foreignkey')
    
    # Drop indexes
    op.drop_index(op.f('ix_mfa_remember_tokens_user_id'), table_name='mfa_remember_tokens')
    op.drop_index('ix_mfa_remember_tokens_ad_user_hash', table_name='mfa_remember_tokens')
    op.drop_index('ix_mfa_remember_tokens_user_hash', table_name='mfa_remember_tokens')
    
    # Recreate old index
    op.create_index('ix_mfa_remember_tokens_user_hash', 'mfa_remember_tokens', ['ad_user_id', 'token_hash'], unique=False)
    
    # Make ad_user_id not nullable again
    op.alter_column('mfa_remember_tokens', 'ad_user_id',
               existing_type=sa.INTEGER(),
               nullable=False)
    
    # Drop user_id column
    op.drop_column('mfa_remember_tokens', 'user_id')










