"""Add AD tables

Revision ID: 005
Revises: 004
Create Date: 2025-01-01 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '005'
down_revision = '004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    # Check if ad_config table already exists
    result = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables 
            WHERE table_name = 'ad_config'
        );
    """))
    if result.scalar():
        # Tables already exist, skip migration
        return
    
    # AD Config table
    op.create_table(
        'ad_config',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('domain', sa.String(), nullable=False),
        sa.Column('server', sa.String(), nullable=False),
        sa.Column('port', sa.Integer(), nullable=True, server_default='389'),
        sa.Column('base_dn', sa.String(), nullable=False),
        sa.Column('bind_username', sa.String(), nullable=False),
        sa.Column('bind_password', sa.String(), nullable=False),
        sa.Column('use_ssl', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    
    # AD Users table
    op.create_table(
        'ad_users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('email', sa.String(), nullable=True),
        sa.Column('display_name', sa.String(), nullable=True),
        sa.Column('distinguished_name', sa.String(), nullable=True),
        sa.Column('sam_account_name', sa.String(), nullable=True),
        sa.Column('user_principal_name', sa.String(), nullable=True),
        sa.Column('user_role', sa.Enum('NONE', 'ADMIN', 'CUSTOMER', name='aduserrole'), nullable=False, server_default='NONE'),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ad_users_username'), 'ad_users', ['username'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_ad_users_username'), table_name='ad_users')
    op.drop_table('ad_users')
    op.drop_table('ad_config')
    op.execute("DROP TYPE IF EXISTS aduserrole")



