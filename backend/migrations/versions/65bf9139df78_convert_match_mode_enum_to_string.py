"""convert_match_mode_enum_to_string

Revision ID: 65bf9139df78
Revises: 016
Create Date: 2025-12-18 21:29:54.695600

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '65bf9139df78'
down_revision = '016'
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
                AND table_name = 'ad_user_host_permissions'
            );
        """)
    )
    
    if not table_check.scalar():
        # Table doesn't exist, skip migration
        return
    
    # Check if column exists
    column_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'ad_user_host_permissions'
                AND column_name = 'match_mode'
            );
        """)
    )
    
    if not column_check.scalar():
        # Column doesn't exist, skip migration
        return
    
    # Step 1: Drop the default value (it depends on the enum type)
    try:
        op.execute("""
            ALTER TABLE ad_user_host_permissions 
            ALTER COLUMN match_mode DROP DEFAULT;
        """)
    except Exception:
        pass  # Default might not exist
    
    # Step 2: Convert match_mode column from enum to VARCHAR
    try:
        op.execute("""
            ALTER TABLE ad_user_host_permissions 
            ALTER COLUMN match_mode TYPE VARCHAR(10) USING match_mode::text;
        """)
    except Exception:
        pass  # Column might already be VARCHAR
    
    # Step 3: Set new default value as string
    try:
        op.execute("""
            ALTER TABLE ad_user_host_permissions 
            ALTER COLUMN match_mode SET DEFAULT 'any';
        """)
    except Exception:
        pass  # Default might already be set
    
    # Step 4: Drop the enum type (now safe since column is VARCHAR)
    op.execute("DROP TYPE IF EXISTS matchmode;")


def downgrade() -> None:
    # Recreate enum type
    op.execute("""
        DO $$ 
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'matchmode') THEN
                CREATE TYPE matchmode AS ENUM ('any', 'all');
            END IF;
        END $$;
    """)
    
    # Convert back to enum
    op.execute("""
        ALTER TABLE ad_user_host_permissions 
        ALTER COLUMN match_mode TYPE matchmode USING match_mode::matchmode;
    """)










