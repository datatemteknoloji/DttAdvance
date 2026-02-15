"""ensure_root_user_has_root_type

Revision ID: d9b4dceab5e7
Revises: 686e4856bf6a
Create Date: 2026-02-13 12:05:46.838410

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd9b4dceab5e7'
down_revision = '686e4856bf6a'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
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
        # Table doesn't exist, skip
        return
    
    # Check if usertype enum exists
    enum_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_type
                WHERE typname = 'usertype'
            );
        """)
    )
    
    if not enum_check.scalar():
        # Enum doesn't exist, skip
        return
    
    # Update root user's user_type to ROOT if it's not already ROOT
    # This ensures existing root users are protected
    connection.execute(
        sa.text("""
            UPDATE users
            SET user_type = 'ROOT'::usertype
            WHERE username = 'root'
            AND (user_type IS NULL OR user_type != 'ROOT'::usertype);
        """)
    )
    
    # Log the update
    result = connection.execute(
        sa.text("""
            SELECT COUNT(*) FROM users
            WHERE username = 'root' AND user_type = 'ROOT'::usertype;
        """)
    )
    count = result.scalar()
    if count > 0:
        print(f"✓ Updated root user to ROOT type (if needed)")


def downgrade() -> None:
    # No downgrade needed - this is a data migration
    # We don't want to change root user back to LOCAL
    pass
