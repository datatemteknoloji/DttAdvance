"""ensure_failed_login_attempts_table

Revision ID: 20260211_172019
Revises: 20260211_171110
Create Date: 2026-02-11 17:20:19

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20260211_172019'
down_revision = '20260211_171110'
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
                AND table_name = 'failed_login_attempts'
            );
        """)
    )
    
    if table_check.scalar():
        # Table already exists, skip
        return
    
    # Create table
    op.create_table(
        'failed_login_attempts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(length=255), nullable=False),
        sa.Column('ip_address', sa.String(length=45), nullable=True),
        sa.Column('attempted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('success', sa.Integer(), nullable=True, server_default='0'),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create indexes
    op.create_index('ix_failed_login_attempts_id', 'failed_login_attempts', ['id'], unique=False)
    op.create_index('ix_failed_login_attempts_username', 'failed_login_attempts', ['username'], unique=False)
    op.create_index('ix_failed_login_attempts_ip_address', 'failed_login_attempts', ['ip_address'], unique=False)
    
    # Create composite indexes
    connection.execute(sa.text("""
        CREATE INDEX IF NOT EXISTS ix_failed_login_attempts_username_time 
        ON failed_login_attempts (username, attempted_at)
    """))
    
    connection.execute(sa.text("""
        CREATE INDEX IF NOT EXISTS ix_failed_login_attempts_ip_time 
        ON failed_login_attempts (ip_address, attempted_at)
    """))


def downgrade() -> None:
    # Drop indexes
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
    
    try:
        op.drop_index('ix_failed_login_attempts_id', table_name='failed_login_attempts')
    except Exception:
        pass
    
    # Drop table
    try:
        op.drop_table('failed_login_attempts')
    except Exception:
        pass

