"""update email notification preferences to system-wide

Revision ID: update_email_prefs_system_wide
Revises: add_email_notification_preferences
Create Date: 2025-01-02 13:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'update_email_prefs_sys'
down_revision = 'add_email_notif_prefs'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing table and constraints/indexes/columns before dropping
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    if 'email_notification_preferences' not in tables:
        # Table doesn't exist, skip migration
        return
    
    # 1. Eski kayıtları sil (kullanıcı bazlı kayıtlar)
    op.execute("DELETE FROM email_notification_preferences")
    
    # Get existing constraints, indexes, and columns
    foreign_keys = [fk['name'] for fk in inspector.get_foreign_keys('email_notification_preferences')]
    check_constraints = [ck['name'] for ck in inspector.get_check_constraints('email_notification_preferences')]
    indexes = [idx['name'] for idx in inspector.get_indexes('email_notification_preferences')]
    columns = [col['name'] for col in inspector.get_columns('email_notification_preferences')]
    
    # 2. Foreign key constraint'lerini kaldır (only if they exist)
    if 'fk_email_prefs_user_id' in foreign_keys:
        op.drop_constraint('fk_email_prefs_user_id', 'email_notification_preferences', type_='foreignkey')
    
    if 'fk_email_prefs_ad_user_id' in foreign_keys:
        op.drop_constraint('fk_email_prefs_ad_user_id', 'email_notification_preferences', type_='foreignkey')
    
    # 3. Unique constraint'leri kaldır (using IF EXISTS for safety)
        op.execute("DROP INDEX IF EXISTS uq_email_prefs_ad_user_id")
        op.execute("DROP INDEX IF EXISTS uq_email_prefs_user_id")
    
    # 4. Check constraint'i kaldır (only if it exists)
    if 'chk_email_prefs_exclusive' in check_constraints:
        op.drop_constraint('chk_email_prefs_exclusive', 'email_notification_preferences', type_='check')
    
    # 5. Index'leri kaldır (only if they exist)
    if 'ix_email_notification_preferences_ad_user_id' in indexes:
        op.drop_index('ix_email_notification_preferences_ad_user_id', table_name='email_notification_preferences')
    
    if 'ix_email_notification_preferences_user_id' in indexes:
        op.drop_index('ix_email_notification_preferences_user_id', table_name='email_notification_preferences')
    
    # 6. user_id ve ad_user_id kolonlarını kaldır (only if they exist)
    if 'ad_user_id' in columns:
        op.drop_column('email_notification_preferences', 'ad_user_id')
    
    if 'user_id' in columns:
        op.drop_column('email_notification_preferences', 'user_id')
    
    # 7. Relationships kaldırıldı (model'de zaten yok)


def downgrade() -> None:
    # Geri alma işlemi - user_id ve ad_user_id kolonlarını geri ekle
    op.add_column('email_notification_preferences', sa.Column('user_id', sa.Integer(), nullable=True))
    op.add_column('email_notification_preferences', sa.Column('ad_user_id', sa.Integer(), nullable=True))
    
    # Foreign key constraint'lerini geri ekle
    op.create_foreign_key('fk_email_prefs_user_id', 'email_notification_preferences', 'users', ['user_id'], ['id'])
    op.create_foreign_key('fk_email_prefs_ad_user_id', 'email_notification_preferences', 'ad_users', ['ad_user_id'], ['id'])
    
    # Index'leri geri ekle
    op.create_index('ix_email_notification_preferences_user_id', 'email_notification_preferences', ['user_id'])
    op.create_index('ix_email_notification_preferences_ad_user_id', 'email_notification_preferences', ['ad_user_id'])
    
    # Unique constraint'leri geri ekle
    op.execute("""
        CREATE UNIQUE INDEX uq_email_prefs_user_id 
        ON email_notification_preferences (user_id) 
        WHERE user_id IS NOT NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_email_prefs_ad_user_id 
        ON email_notification_preferences (ad_user_id) 
        WHERE ad_user_id IS NOT NULL
    """)
    
    # Check constraint'i geri ekle
    op.create_check_constraint(
        'chk_email_prefs_exclusive',
        'email_notification_preferences',
        '(user_id IS NULL AND ad_user_id IS NOT NULL) OR (user_id IS NOT NULL AND ad_user_id IS NULL)'
    )

