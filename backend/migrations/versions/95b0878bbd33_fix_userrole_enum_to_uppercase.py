"""fix_userrole_enum_to_uppercase

Revision ID: 95b0878bbd33
Revises: 247cc54d7e9f
Create Date: 2026-01-23 23:21:45.798513

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '95b0878bbd33'
down_revision = '247cc54d7e9f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if 'NONE' already exists in userrole enum
    result = connection.execute(
        sa.text("SELECT 1 FROM pg_enum WHERE enumlabel = 'NONE' AND enumtypid = (SELECT oid FROM pg_type WHERE typname = 'userrole')")
    ).fetchone()
    
    if not result:
        # Add 'NONE' to enum (uppercase to match ADUserRole)
        op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'NONE'")
    
    # Update any existing 'none' (lowercase) records to 'NONE' (uppercase)
    # Note: We can't directly change enum values, so we'll update via text casting
    lowercase_count = connection.execute(
        sa.text("SELECT COUNT(*) FROM users WHERE role::text = 'none'")
    ).scalar()
    
    if lowercase_count > 0:
        # Update 'none' to 'NONE' - we need to use a workaround
        # Since we can't directly cast 'none' to 'NONE', we'll:
        # 1. Set to a temporary value (ADMIN)
        # 2. Then set to NONE
        # But this is risky if user actually has ADMIN role
        # Better approach: Update via text comparison
        connection.execute(sa.text("""
            UPDATE users 
            SET role = 'NONE'::userrole
            WHERE role::text = 'none'
        """))
        connection.commit()


def downgrade() -> None:
    # Note: PostgreSQL does not support removing enum values directly
    # We'll leave 'NONE' in the enum
    pass
