"""ensure_mfa_secrets_table

Revision ID: 20260211_175500
Revises: 20260211_174230
Create Date: 2026-02-11 17:55:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '20260211_175500'
down_revision = '20260211_174230'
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
                AND table_name = 'mfa_secrets'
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
        'mfa_secrets',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('ad_user_id', sa.Integer(), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('secret', sa.String(length=32), nullable=False),
        sa.Column('backup_codes', postgresql.ARRAY(sa.String(length=64)), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create indexes
    op.create_index('ix_mfa_secrets_id', 'mfa_secrets', ['id'], unique=False)
    op.create_index('ix_mfa_secrets_ad_user_id', 'mfa_secrets', ['ad_user_id'], unique=False)
    op.create_index('ix_mfa_secrets_user_id', 'mfa_secrets', ['user_id'], unique=False)
    
    # Create foreign keys if referenced tables exist
    if ad_users_exists:
        try:
            op.create_foreign_key(
                'fk_mfa_secrets_ad_user_id',
                'mfa_secrets',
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
                'fk_mfa_secrets_user_id',
                'mfa_secrets',
                'users',
                ['user_id'],
                ['id'],
                ondelete='CASCADE'
            )
        except Exception:
            pass  # Foreign key might already exist
    
    # Create unique indexes for ad_user_id and user_id (partial indexes for non-null values)
    connection.execute(sa.text("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_mfa_secrets_ad_user_id 
        ON mfa_secrets (ad_user_id) 
        WHERE ad_user_id IS NOT NULL
    """))
    
    connection.execute(sa.text("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_mfa_secrets_user_id 
        ON mfa_secrets (user_id) 
        WHERE user_id IS NOT NULL
    """))


def downgrade() -> None:
    # Drop unique indexes
    try:
        connection = op.get_bind()
        connection.execute(sa.text("DROP INDEX IF EXISTS uq_mfa_secrets_user_id"))
    except Exception:
        pass
    
    try:
        connection = op.get_bind()
        connection.execute(sa.text("DROP INDEX IF EXISTS uq_mfa_secrets_ad_user_id"))
    except Exception:
        pass
    
    # Drop foreign keys
    try:
        op.drop_constraint('fk_mfa_secrets_user_id', 'mfa_secrets', type_='foreignkey')
    except Exception:
        pass
    
    try:
        op.drop_constraint('fk_mfa_secrets_ad_user_id', 'mfa_secrets', type_='foreignkey')
    except Exception:
        pass
    
    # Drop indexes
    try:
        op.drop_index('ix_mfa_secrets_user_id', table_name='mfa_secrets')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_mfa_secrets_ad_user_id', table_name='mfa_secrets')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_mfa_secrets_id', table_name='mfa_secrets')
    except Exception:
        pass
    
    # Drop table
    try:
        op.drop_table('mfa_secrets')
    except Exception:
        pass

