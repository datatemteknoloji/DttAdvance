"""add user_id to mfa_secrets for local user support

Revision ID: 018_add_user_id_to_mfa_secrets
Revises: 017_add_local_user_support
Create Date: 2025-01-15
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "018"
down_revision = "017"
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
    if not table_check.scalar():
        # Table doesn't exist, skip migration
        return
    
    # Check if user_id column already exists
    result = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'mfa_secrets' AND column_name = 'user_id'
            );
        """)
    )
    if result.scalar():
        # Column already exists, skip migration
        return
    
    # Check if ad_user_id has unique constraint and drop it if exists
    # (PostgreSQL allows NULL in unique columns, but we want to ensure clean state)
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    
    # Get unique constraints
    unique_constraints = conn.execute(
        sa.text("""
            SELECT constraint_name 
            FROM information_schema.table_constraints 
            WHERE table_name = 'mfa_secrets' 
            AND constraint_type = 'UNIQUE'
            AND constraint_name LIKE '%ad_user_id%'
        """)
    ).fetchall()
    
    # Drop unique constraint on ad_user_id if exists
    for constraint in unique_constraints:
        op.drop_constraint(constraint[0], 'mfa_secrets', type_='unique')
    
    # Make ad_user_id nullable
    op.alter_column('mfa_secrets', 'ad_user_id', nullable=True)
    
    # Re-add unique constraint with partial index (only for non-null values)
    # Using raw SQL because Alembic doesn't support postgresql_where in create_unique_constraint
    conn.execute(
        sa.text("""
            CREATE UNIQUE INDEX uq_mfa_secrets_ad_user_id 
            ON mfa_secrets (ad_user_id) 
            WHERE ad_user_id IS NOT NULL
        """)
    )
    
    # Add user_id column (nullable, for local users)
    op.add_column(
        'mfa_secrets',
        sa.Column('user_id', sa.Integer(), nullable=True)
    )
    
    # Add foreign key constraint
    op.create_foreign_key(
        'fk_mfa_secrets_user_id',
        'mfa_secrets',
        'users',
        ['user_id'],
        ['id'],
        ondelete='CASCADE'
    )
    
    # Add unique constraint for user_id (only for non-null values)
    # Using raw SQL because Alembic doesn't support postgresql_where in create_unique_constraint
    conn.execute(
        sa.text("""
            CREATE UNIQUE INDEX uq_mfa_secrets_user_id 
            ON mfa_secrets (user_id) 
            WHERE user_id IS NOT NULL
        """)
    )
    
    # Add check constraint: either ad_user_id or user_id must be set (but not both)
    # Note: PostgreSQL doesn't support CHECK constraints easily in Alembic, so we'll handle this in the model
    # For now, we'll rely on application-level validation


def downgrade() -> None:
    # Drop unique indexes (they are indexes, not constraints)
    conn = op.get_bind()
    try:
        conn.execute(sa.text("DROP INDEX IF EXISTS uq_mfa_secrets_user_id"))
    except:
        pass  # Index might not exist
    
    try:
        conn.execute(sa.text("DROP INDEX IF EXISTS uq_mfa_secrets_ad_user_id"))
    except:
        pass  # Index might not exist
    
    # Drop foreign key
    try:
        op.drop_constraint('fk_mfa_secrets_user_id', 'mfa_secrets', type_='foreignkey')
    except:
        pass  # Constraint might not exist
    
    # Drop user_id column
    try:
        op.drop_column('mfa_secrets', 'user_id')
    except:
        pass  # Column might not exist
    
    # Make ad_user_id not nullable again and restore unique constraint
    op.alter_column('mfa_secrets', 'ad_user_id', nullable=False)
    
    # Restore original unique constraint on ad_user_id
    try:
        op.create_unique_constraint('uq_mfa_secrets_ad_user_id_old', 'mfa_secrets', ['ad_user_id'])
    except:
        pass  # Constraint might already exist

