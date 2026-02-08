"""add email notification preferences table

Revision ID: add_email_notification_preferences
Revises: 20260102_194932_add_items_per_page_to_user_preferences
Create Date: 2025-01-02 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_email_notif_prefs'
down_revision = 'add_items_per_page'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing tables
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Create table only if it doesn't exist
    if 'email_notification_preferences' not in tables:
        op.create_table(
        'email_notification_preferences',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('ad_user_id', sa.Integer(), nullable=True),
        sa.Column('vm_power_state', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('problem_alerts', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('backup_completion', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('security_events', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('vcenter_sync_failures', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('announcement_created', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_email_prefs_user_id'),
        sa.ForeignKeyConstraint(['ad_user_id'], ['ad_users.id'], name='fk_email_prefs_ad_user_id'),
        )
        
        # Create indexes
        op.create_index('ix_email_notification_preferences_user_id', 'email_notification_preferences', ['user_id'])
        op.create_index('ix_email_notification_preferences_ad_user_id', 'email_notification_preferences', ['ad_user_id'])
        
        # Create unique constraints (partial indexes for NULL values)
        # PostgreSQL'de NULL değerler unique constraint'e dahil edilmez, bu yüzden partial index kullanıyoruz
        op.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_email_prefs_user_id 
            ON email_notification_preferences (user_id) 
            WHERE user_id IS NOT NULL
        """)
        op.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_email_prefs_ad_user_id 
            ON email_notification_preferences (ad_user_id) 
            WHERE ad_user_id IS NOT NULL
        """)
        
        # Create check constraint: Sadece user_id veya ad_user_id'den biri dolu olmalı
        op.create_check_constraint(
            'chk_email_prefs_exclusive',
            'email_notification_preferences',
            '(user_id IS NULL AND ad_user_id IS NOT NULL) OR (user_id IS NOT NULL AND ad_user_id IS NULL)'
        )


def downgrade() -> None:
    # Drop check constraint
    op.drop_constraint('chk_email_prefs_exclusive', 'email_notification_preferences', type_='check')
    
    # Drop unique indexes
    op.execute("DROP INDEX IF EXISTS uq_email_prefs_ad_user_id")
    op.execute("DROP INDEX IF EXISTS uq_email_prefs_user_id")
    
    # Drop regular indexes
    op.drop_index('ix_email_notification_preferences_ad_user_id', table_name='email_notification_preferences')
    op.drop_index('ix_email_notification_preferences_user_id', table_name='email_notification_preferences')
    
    # Drop table
    op.drop_table('email_notification_preferences')

