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
    # Add user_id column to mfa_remember_tokens for local users
    op.add_column('mfa_remember_tokens', sa.Column('user_id', sa.Integer(), nullable=True))
    
    # Make ad_user_id nullable (for local users)
    op.alter_column('mfa_remember_tokens', 'ad_user_id',
               existing_type=sa.INTEGER(),
               nullable=True)
    
    # Drop old index
    op.drop_index('ix_mfa_remember_tokens_user_hash', table_name='mfa_remember_tokens')
    
    # Create new indexes
    op.create_index('ix_mfa_remember_tokens_user_hash', 'mfa_remember_tokens', ['user_id', 'token_hash'], unique=False)
    op.create_index('ix_mfa_remember_tokens_ad_user_hash', 'mfa_remember_tokens', ['ad_user_id', 'token_hash'], unique=False)
    op.create_index(op.f('ix_mfa_remember_tokens_user_id'), 'mfa_remember_tokens', ['user_id'], unique=False)
    
    # Add foreign key for user_id
    op.create_foreign_key('mfa_remember_tokens_user_id_fkey', 'mfa_remember_tokens', 'users', ['user_id'], ['id'], ondelete='CASCADE')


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










