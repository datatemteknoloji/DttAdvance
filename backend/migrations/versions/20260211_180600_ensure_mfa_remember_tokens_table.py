"""ensure_mfa_remember_tokens_table

Revision ID: 20260211_180600
Revises: 20260211_180500
Create Date: 2026-02-11 18:06:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20260211_180600'
down_revision = '20260211_180500'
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
    
    if table_check.scalar():
        # Table already exists, skip
        return
    
    # Check if referenced tables exist
    ad_users_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'ad_users'
            );
        """)
    )
    ad_users_exists = ad_users_check.scalar()
    
    users_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'users'
            );
        """)
    )
    users_exists = users_check.scalar()
    
    # Create table
    op.create_table(
        'mfa_remember_tokens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('ad_user_id', sa.Integer(), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('device_info', sa.String(length=500), nullable=True),
        sa.Column('device_fingerprint', sa.String(length=64), nullable=True),
        sa.Column('ip_address', sa.String(length=45), nullable=True),
        sa.Column('country', sa.String(length=100), nullable=True),
        sa.Column('city', sa.String(length=100), nullable=True),
        sa.Column('country_code', sa.String(length=10), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create indexes
    op.create_index('ix_mfa_remember_tokens_id', 'mfa_remember_tokens', ['id'], unique=False)
    op.create_index('ix_mfa_remember_tokens_ad_user_id', 'mfa_remember_tokens', ['ad_user_id'], unique=False)
    op.create_index('ix_mfa_remember_tokens_user_id', 'mfa_remember_tokens', ['user_id'], unique=False)
    
    # Create foreign keys if referenced tables exist
    if ad_users_exists:
        try:
            op.create_foreign_key(
                'fk_mfa_remember_tokens_ad_user_id',
                'mfa_remember_tokens',
                'ad_users',
                ['ad_user_id'],
                ['id'],
                ondelete='CASCADE'
            )
        except Exception:
            pass  # Foreign key might already exist
    
    if users_exists:
        try:
            op.create_foreign_key(
                'fk_mfa_remember_tokens_user_id',
                'mfa_remember_tokens',
                'users',
                ['user_id'],
                ['id'],
                ondelete='CASCADE'
            )
        except Exception:
            pass  # Foreign key might already exist
    
    # Create composite indexes
    connection.execute(sa.text("""
        CREATE INDEX IF NOT EXISTS ix_mfa_remember_tokens_ad_user_hash 
        ON mfa_remember_tokens (ad_user_id, token_hash)
    """))
    
    connection.execute(sa.text("""
        CREATE INDEX IF NOT EXISTS ix_mfa_remember_tokens_user_hash 
        ON mfa_remember_tokens (user_id, token_hash)
    """))


def downgrade() -> None:
    # Drop composite indexes
    try:
        connection = op.get_bind()
        connection.execute(sa.text("DROP INDEX IF EXISTS ix_mfa_remember_tokens_user_hash"))
    except Exception:
        pass
    
    try:
        connection = op.get_bind()
        connection.execute(sa.text("DROP INDEX IF EXISTS ix_mfa_remember_tokens_ad_user_hash"))
    except Exception:
        pass
    
    # Drop foreign keys
    try:
        op.drop_constraint('fk_mfa_remember_tokens_user_id', 'mfa_remember_tokens', type_='foreignkey')
    except Exception:
        pass
    
    try:
        op.drop_constraint('fk_mfa_remember_tokens_ad_user_id', 'mfa_remember_tokens', type_='foreignkey')
    except Exception:
        pass
    
    # Drop indexes
    try:
        op.drop_index('ix_mfa_remember_tokens_user_id', table_name='mfa_remember_tokens')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_mfa_remember_tokens_ad_user_id', table_name='mfa_remember_tokens')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_mfa_remember_tokens_id', table_name='mfa_remember_tokens')
    except Exception:
        pass
    
    # Drop table
    try:
        op.drop_table('mfa_remember_tokens')
    except Exception:
        pass

