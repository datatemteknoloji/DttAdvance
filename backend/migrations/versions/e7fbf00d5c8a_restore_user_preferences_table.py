"""restore_user_preferences_table

Revision ID: e7fbf00d5c8a
Revises: 1e8faf8081f9
Create Date: 2026-01-12 19:40:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.sql import func


# revision identifiers, used by Alembic.
revision = 'e7fbf00d5c8a'
down_revision = '1e8faf8081f9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check if table exists before creating
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    tables = inspector.get_table_names()
    
    if 'user_preferences' not in tables:
        # Create user_preferences table
        op.create_table(
            'user_preferences',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('username', sa.String(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=True),
            sa.Column('language', sa.String(), nullable=True),
            sa.Column('theme_mode', sa.String(), nullable=True),
            sa.Column('items_per_page', sa.Integer(), nullable=True, default=20),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=func.now(), nullable=True),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        
        # Create indexes
        op.create_index('ix_user_preferences_username', 'user_preferences', ['username'], unique=False)
        op.create_index('ix_user_preferences_user_id', 'user_preferences', ['user_id'], unique=True)
    else:
        # Table exists, check if items_per_page column exists
        columns = [col['name'] for col in inspector.get_columns('user_preferences')]
        if 'items_per_page' not in columns:
            op.add_column('user_preferences', sa.Column('items_per_page', sa.Integer(), nullable=True, default=20))
            op.execute("UPDATE user_preferences SET items_per_page = 20 WHERE items_per_page IS NULL")


def downgrade() -> None:
    # Drop indexes
    try:
        op.drop_index('ix_user_preferences_user_id', table_name='user_preferences')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_user_preferences_username', table_name='user_preferences')
    except Exception:
        pass
    
    # Drop table
    try:
        op.drop_table('user_preferences')
    except Exception:
        pass
