"""ensure_user_preferences_table

Revision ID: 20260211_174230
Revises: 20260211_172019
Create Date: 2026-02-11 17:42:30

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20260211_174230'
down_revision = '20260211_172019'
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
                AND table_name = 'user_preferences'
            );
        """)
    )
    
    if table_check.scalar():
        # Table already exists, skip
        return
    
    # Create table
    op.create_table(
        'user_preferences',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('language', sa.String(), nullable=True),
        sa.Column('theme_mode', sa.String(), nullable=True),
        sa.Column('items_per_page', sa.Integer(), nullable=True, server_default='20'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create indexes
    op.create_index('ix_user_preferences_id', 'user_preferences', ['id'], unique=False)
    op.create_index('ix_user_preferences_username', 'user_preferences', ['username'], unique=False)
    
    # Create unique index for user_id if users table exists
    users_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'users'
            );
        """)
    )
    
    if users_check.scalar():
        try:
            op.create_foreign_key(
                'fk_user_preferences_user_id',
                'user_preferences',
                'users',
                ['user_id'],
                ['id'],
                ondelete='CASCADE'
            )
        except Exception:
            pass  # Foreign key might already exist
    
    # Create unique constraint on user_id
    try:
        op.create_unique_constraint('uq_user_preferences_user_id', 'user_preferences', ['user_id'])
    except Exception:
        pass  # Constraint might already exist


def downgrade() -> None:
    # Drop unique constraint
    try:
        op.drop_constraint('uq_user_preferences_user_id', 'user_preferences', type_='unique')
    except Exception:
        pass
    
    # Drop foreign key
    try:
        op.drop_constraint('fk_user_preferences_user_id', 'user_preferences', type_='foreignkey')
    except Exception:
        pass
    
    # Drop indexes
    try:
        op.drop_index('ix_user_preferences_username', table_name='user_preferences')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_user_preferences_id', table_name='user_preferences')
    except Exception:
        pass
    
    # Drop table
    try:
        op.drop_table('user_preferences')
    except Exception:
        pass

