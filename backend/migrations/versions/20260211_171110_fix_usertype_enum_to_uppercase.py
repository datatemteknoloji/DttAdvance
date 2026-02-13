"""fix_usertype_enum_to_uppercase

Revision ID: 20260211_171110
Revises: 20260202_151834
Create Date: 2026-02-11 17:11:10

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '20260211_171110'
down_revision = '20260202_151834'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if usertype enum exists
    enum_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_type WHERE typname = 'usertype'
            );
        """)
    )
    
    if not enum_check.scalar():
        # Enum doesn't exist, skip migration
        return
    
    # Check if users table exists
    table_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'users'
            );
        """)
    )
    
    if not table_check.scalar():
        # Table doesn't exist, skip migration
        return
    
    # Check current enum values
    current_values = connection.execute(
        sa.text("""
            SELECT enumlabel FROM pg_enum
            WHERE enumtypid = (SELECT oid FROM pg_type WHERE typname = 'usertype')
            ORDER BY enumsortorder;
        """)
    ).fetchall()
    
    current_labels = [row[0] for row in current_values]
    
    # If already uppercase, skip
    if all(label.isupper() for label in current_labels):
        return
    
    # Create new uppercase enum type
    try:
        op.execute("CREATE TYPE usertype_new AS ENUM ('ROOT', 'LOCAL', 'AD')")
    except Exception:
        # Enum might already exist, check if it's the new one
        new_enum_check = connection.execute(
            sa.text("""
                SELECT EXISTS (
                    SELECT 1 FROM pg_type WHERE typname = 'usertype_new'
                );
            """)
        )
        if not new_enum_check.scalar():
            raise
    
    # Update users table: change column type to new enum
    try:
        # First, drop default value (it depends on the old enum type)
        try:
            op.execute("ALTER TABLE users ALTER COLUMN user_type DROP DEFAULT")
        except Exception:
            pass  # Default might not exist
        
        # Change column type (this will convert values automatically via USING clause)
        op.execute("ALTER TABLE users ALTER COLUMN user_type TYPE usertype_new USING CASE WHEN user_type::text = 'root' THEN 'ROOT'::usertype_new WHEN user_type::text = 'local' THEN 'LOCAL'::usertype_new WHEN user_type::text = 'ad' THEN 'AD'::usertype_new ELSE 'LOCAL'::usertype_new END")
        
        # Set new default value
        try:
            op.execute("ALTER TABLE users ALTER COLUMN user_type SET DEFAULT 'LOCAL'::usertype_new")
        except Exception:
            pass  # Default might already be set
        
        # Drop old enum and rename new one
        op.execute("DROP TYPE usertype")
        op.execute("ALTER TYPE usertype_new RENAME TO usertype")
    except Exception as e:
        # If migration fails, try to clean up
        try:
            op.execute("DROP TYPE IF EXISTS usertype_new")
        except Exception:
            pass
        raise


def downgrade() -> None:
    connection = op.get_bind()
    
    # Check if usertype enum exists
    enum_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_type WHERE typname = 'usertype'
            );
        """)
    )
    
    if not enum_check.scalar():
        return
    
    # Check if users table exists
    table_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'users'
            );
        """)
    )
    
    if not table_check.scalar():
        return
    
    # Create lowercase enum type
    try:
        op.execute("CREATE TYPE usertype_old AS ENUM ('root', 'local', 'ad')")
    except Exception:
        pass
    
    # Update users table: change column type to lowercase enum
    try:
        # Update existing values to lowercase
        connection.execute(sa.text("""
            UPDATE users 
            SET user_type = CASE 
                WHEN user_type::text = 'ROOT' THEN 'root'::usertype_old
                WHEN user_type::text = 'LOCAL' THEN 'local'::usertype_old
                WHEN user_type::text = 'AD' THEN 'ad'::usertype_old
                ELSE 'local'::usertype_old
            END
        """))
        connection.commit()
        
        # Change column type
        op.execute("ALTER TABLE users ALTER COLUMN user_type TYPE usertype_old USING user_type::text::usertype_old")
        
        # Drop uppercase enum and rename old one
        op.execute("DROP TYPE usertype")
        op.execute("ALTER TYPE usertype_old RENAME TO usertype")
    except Exception as e:
        # If migration fails, try to clean up
        try:
            op.execute("DROP TYPE IF EXISTS usertype_old")
        except Exception:
            pass
        raise

