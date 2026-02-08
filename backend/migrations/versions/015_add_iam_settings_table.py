"""add iam_settings table

Revision ID: 015
Revises: 014
Create Date: 2025-12-16

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '015'
down_revision = '014'
branch_labels = None
depends_on = None


def upgrade():
    # Create iam_settings table (only if it doesn't exist)
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    if 'iam_settings' not in tables:
        # Create table
        op.create_table(
            'iam_settings',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('key', sa.String(length=255), nullable=False),
            sa.Column('value', sa.Text(), nullable=True),
            sa.Column('value_type', sa.String(length=50), nullable=False, server_default='string'),
            sa.Column('description', sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('key')
        )
        op.create_index('ix_iam_settings_id', 'iam_settings', ['id'])
        op.create_index('ix_iam_settings_key', 'iam_settings', ['key'])
        
        # Insert default SSO settings
        op.execute("""
            INSERT INTO iam_settings (key, value, value_type, description)
            VALUES 
                ('sso_enabled', 'false', 'boolean', 'Enable/disable SSO (Single Sign-On) authentication'),
                ('sso_service_principal', NULL, 'string', 'Service principal for SSO (e.g., HTTP/datacop.datatem.local@DATATEM.LOCAL)'),
                ('sso_keytab_path', NULL, 'string', 'Path to keytab file for SSO authentication')
        """)
    else:
        # Table already exists, check if default settings exist
        result = conn.execute(sa.text("SELECT COUNT(*) FROM iam_settings WHERE key IN ('sso_enabled', 'sso_service_principal', 'sso_keytab_path')"))
        count = result.scalar()
        if count == 0:
            # Insert default settings if they don't exist
            op.execute("""
                INSERT INTO iam_settings (key, value, value_type, description)
                VALUES 
                    ('sso_enabled', 'false', 'boolean', 'Enable/disable SSO (Single Sign-On) authentication'),
                    ('sso_service_principal', NULL, 'string', 'Service principal for SSO (e.g., HTTP/datacop.datatem.local@DATATEM.LOCAL)'),
                    ('sso_keytab_path', NULL, 'string', 'Path to keytab file for SSO authentication')
            """)


def downgrade():
    op.drop_index('ix_iam_settings_key', table_name='iam_settings')
    op.drop_index('ix_iam_settings_id', table_name='iam_settings')
    op.drop_table('iam_settings')
