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
    # Add items_per_page column to user_preferences table
    op.add_column('user_preferences', sa.Column('items_per_page', sa.Integer(), nullable=True))
    
    # Set default value to 20 for existing records
    op.execute("UPDATE user_preferences SET items_per_page = 20 WHERE items_per_page IS NULL")


def downgrade() -> None:
    # Remove items_per_page column
    op.drop_column('user_preferences', 'items_per_page')

