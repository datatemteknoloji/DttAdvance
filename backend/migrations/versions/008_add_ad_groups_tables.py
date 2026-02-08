"""Add AD groups tables

Revision ID: 008
Revises: 007
Create Date: 2025-01-15 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '008'
down_revision = '007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    # Check if ad_groups table already exists
    result = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables 
            WHERE table_name = 'ad_groups'
        );
    """))
    if result.scalar():
        # Tables already exist, skip migration
        return
    
    # Create ADGroupRole enum (if not exists)
    connection = op.get_bind()
    enum_check = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1 FROM pg_type 
            WHERE typname = 'adgrouprole'
        );
    """))
    if not enum_check.scalar():
        op.execute("CREATE TYPE adgrouprole AS ENUM ('NONE', 'ADMIN', 'CUSTOMER')")
    
    # AD Groups table
    op.create_table(
        'ad_groups',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('group_name', sa.String(), nullable=False),
        sa.Column('distinguished_name', sa.String(), nullable=True),
        sa.Column('sam_account_name', sa.String(), nullable=True),
        sa.Column('group_role', postgresql.ENUM('NONE', 'ADMIN', 'CUSTOMER', name='adgrouprole', create_type=False), nullable=False, server_default='NONE'),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ad_groups_group_name'), 'ad_groups', ['group_name'], unique=True)
    op.create_index(op.f('ix_ad_groups_distinguished_name'), 'ad_groups', ['distinguished_name'], unique=True)
    
    # AD Group Members (many-to-many relationship table)
    op.create_table(
        'ad_group_members',
        sa.Column('group_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['group_id'], ['ad_groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['ad_users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('group_id', 'user_id')
    )
    op.create_index(op.f('ix_ad_group_members_group_id'), 'ad_group_members', ['group_id'])
    op.create_index(op.f('ix_ad_group_members_user_id'), 'ad_group_members', ['user_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_ad_group_members_user_id'), table_name='ad_group_members')
    op.drop_index(op.f('ix_ad_group_members_group_id'), table_name='ad_group_members')
    op.drop_table('ad_group_members')
    op.drop_index(op.f('ix_ad_groups_distinguished_name'), table_name='ad_groups')
    op.drop_index(op.f('ix_ad_groups_group_name'), table_name='ad_groups')
    op.drop_table('ad_groups')
    op.execute("DROP TYPE IF EXISTS adgrouprole")

