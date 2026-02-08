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
    # Step 1: Drop the default value (it depends on the enum type)
    op.execute("""
        ALTER TABLE ad_user_host_permissions 
        ALTER COLUMN match_mode DROP DEFAULT;
    """)
    
    # Step 2: Convert match_mode column from enum to VARCHAR
    op.execute("""
        ALTER TABLE ad_user_host_permissions 
        ALTER COLUMN match_mode TYPE VARCHAR(10) USING match_mode::text;
    """)
    
    # Step 3: Set new default value as string
    op.execute("""
        ALTER TABLE ad_user_host_permissions 
        ALTER COLUMN match_mode SET DEFAULT 'any';
    """)
    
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










