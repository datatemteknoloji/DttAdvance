"""add_none_role_to_userrole_enum

Revision ID: 01601a9b7cc6
Revises: 018
Create Date: 2026-01-23 22:20:47.802747

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '01601a9b7cc6'
down_revision = '018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add 'NONE' to userrole enum (uppercase to match ADUserRole)
    connection = op.get_bind()
    
    # Check if 'NONE' already exists in enum
    result = connection.execute(
        sa.text("SELECT 1 FROM pg_enum WHERE enumlabel = 'NONE' AND enumtypid = (SELECT oid FROM pg_type WHERE typname = 'userrole')")
    ).fetchone()
    
    if not result:
        # Check if 'none' (lowercase) exists and remove it first if needed
        lowercase_result = connection.execute(
            sa.text("SELECT 1 FROM pg_enum WHERE enumlabel = 'none' AND enumtypid = (SELECT oid FROM pg_type WHERE typname = 'userrole')")
        ).fetchone()
        
        if lowercase_result:
            # Update existing records that use 'none' to 'NONE'
            connection.execute(sa.text("UPDATE users SET role = 'NONE'::userrole WHERE role::text = 'none'"))
            connection.commit()
            
            # Remove 'none' from enum (requires recreating the enum type)
            # For now, we'll just add 'NONE' and leave 'none' (PostgreSQL doesn't support removing enum values easily)
            # The application will use 'NONE' going forward
        
        # Add 'NONE' to userrole enum
        op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'NONE'")


def downgrade() -> None:
    # Note: PostgreSQL does not support removing enum values directly
    # This would require recreating the enum type, which is complex
    # For now, we'll leave the enum value in place
    pass
