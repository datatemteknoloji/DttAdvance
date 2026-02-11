"""add items_per_page to user_preferences

Revision ID: add_items_per_page_to_user_preferences
Revises: remove_vm_id_unique_composite
Create Date: 2025-01-02 19:49:32.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'add_items_per_page'
down_revision = 'remove_vm_id_unique_composite'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if table exists
    from sqlalchemy import inspect
    inspector = inspect(connection)
    tables = inspector.get_table_names()
    
    # Add items_per_page column to user_preferences table only if table exists
    if 'user_preferences' in tables:
        columns = [col['name'] for col in inspector.get_columns('user_preferences')]
        if 'items_per_page' not in columns:
            try:
                op.add_column('user_preferences', sa.Column('items_per_page', sa.Integer(), nullable=True))
                
                # Set default value to 20 for existing records
                try:
                    op.execute(sa.text("UPDATE user_preferences SET items_per_page = 20 WHERE items_per_page IS NULL"))
                except Exception:
                    pass  # Update might fail if table is empty
            except Exception:
                pass  # Column might already exist


def downgrade() -> None:
    connection = op.get_bind()
    
    # Check if table exists
    from sqlalchemy import inspect
    inspector = inspect(connection)
    tables = inspector.get_table_names()
    
    # Remove items_per_page column only if table exists
    if 'user_preferences' in tables:
        try:
            op.drop_column('user_preferences', 'items_per_page')
        except Exception:
            pass  # Column might not exist

