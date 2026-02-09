"""restore_failed_login_attempts_table

Revision ID: 1e8faf8081f9
Revises: 8441d0bdc7db
Create Date: 2026-01-12 14:49:20.381756

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '1e8faf8081f9'
down_revision = '8441d0bdc7db'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Restore failed_login_attempts table (was accidentally dropped in previous migration)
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
    # Drop indexes
    op.drop_index('ix_failed_login_attempts_ip_time', table_name='failed_login_attempts')
    op.drop_index('ix_failed_login_attempts_username_time', table_name='failed_login_attempts')
    op.drop_index('ix_failed_login_attempts_ip_address', table_name='failed_login_attempts')
    op.drop_index('ix_failed_login_attempts_username', table_name='failed_login_attempts')
    
    # Drop table
    op.drop_table('failed_login_attempts')










