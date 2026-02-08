"""Add failed_login_attempts table

Revision ID: 49bc365eda14
Revises: 8ca549a91ab1
Create Date: 2026-01-13 13:33:10.725969

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '49bc365eda14'
down_revision = '8ca549a91ab1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create failed_login_attempts table if it doesn't exist
    # Check if table exists first to avoid errors
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()
    
    if 'failed_login_attempts' not in tables:
        op.create_table(
            'failed_login_attempts',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('username', sa.String(length=255), nullable=False),
            sa.Column('ip_address', sa.String(length=45), nullable=True),
            sa.Column('attempted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('success', sa.Integer(), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        
        # Create indexes
        op.create_index('ix_failed_login_attempts_username', 'failed_login_attempts', ['username'])
        op.create_index('ix_failed_login_attempts_ip_address', 'failed_login_attempts', ['ip_address'])
        op.create_index('ix_failed_login_attempts_username_time', 'failed_login_attempts', ['username', 'attempted_at'])
        op.create_index('ix_failed_login_attempts_ip_time', 'failed_login_attempts', ['ip_address', 'attempted_at'])


def downgrade() -> None:
    # Drop indexes (handle errors if they don't exist)
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    
    try:
        op.drop_index('ix_failed_login_attempts_ip_time', table_name='failed_login_attempts')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_failed_login_attempts_username_time', table_name='failed_login_attempts')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_failed_login_attempts_ip_address', table_name='failed_login_attempts')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_failed_login_attempts_username', table_name='failed_login_attempts')
    except Exception:
        pass
    
    # Drop table
    try:
        op.drop_table('failed_login_attempts')
    except Exception:
        pass










