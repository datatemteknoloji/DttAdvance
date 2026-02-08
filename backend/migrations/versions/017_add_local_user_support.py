"""add local user support

Revision ID: 017
Revises: 216f3bd8dd91
Create Date: 2025-01-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "017"
down_revision = "216f3bd8dd91"  # Changed from "016" to merge with main branch
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if user_type column already exists
    result = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'users' AND column_name = 'user_type'
            );
        """)
    )
    if result.scalar():
        # Column already exists, skip migration
        return
    
    # Create UserType enum type
    op.execute("CREATE TYPE usertype AS ENUM ('root', 'local', 'ad')")
    
    # Add user_type column to users table
    op.add_column(
        'users',
        sa.Column('user_type', postgresql.ENUM('root', 'local', 'ad', name='usertype'), nullable=False, server_default='local')
    )
    
    # Update existing users: root user -> 'root', others -> 'local'
    op.execute("""
        UPDATE users 
        SET user_type = CASE 
            WHEN username = 'root' THEN 'root'::usertype
            ELSE 'local'::usertype
        END
    """)
    
    # Create user_host_targets table
    op.create_table(
        'user_host_targets',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('host_target_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['host_target_id'], ['host_targets.id'], ondelete='CASCADE'),
    )
    op.create_index(op.f('ix_user_host_targets_id'), 'user_host_targets', ['id'], unique=False)
    op.create_index(
        'uq_user_host_target',
        'user_host_targets',
        ['user_id', 'host_target_id'],
        unique=True,
    )
    
    # Create user_host_permissions table
    op.create_table(
        'user_host_permissions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('console_permission', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('power_permission', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('iso_permission', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('user_id', name='uq_user_host_permissions_user_id'),
    )
    op.create_index(op.f('ix_user_host_permissions_id'), 'user_host_permissions', ['id'], unique=False)
    op.create_index(op.f('ix_user_host_permissions_user_id'), 'user_host_permissions', ['user_id'], unique=True)


def downgrade() -> None:
    # Drop indexes
    op.drop_index(op.f('ix_user_host_permissions_user_id'), table_name='user_host_permissions')
    op.drop_index(op.f('ix_user_host_permissions_id'), table_name='user_host_permissions')
    op.drop_table('user_host_permissions')
    
    op.drop_index('uq_user_host_target', table_name='user_host_targets')
    op.drop_index(op.f('ix_user_host_targets_id'), table_name='user_host_targets')
    op.drop_table('user_host_targets')
    
    # Drop user_type column
    op.drop_column('users', 'user_type')
    
    # Drop enum type
    op.execute("DROP TYPE IF EXISTS usertype")

