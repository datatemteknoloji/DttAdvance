"""add_cascade_delete_to_audit_logs_user_id

Revision ID: 2f4b2e1df3a8
Revises: 95b0878bbd33
Create Date: 2026-01-24 00:04:09.740739

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '2f4b2e1df3a8'
down_revision = '95b0878bbd33'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    
    # Check if tables exist
    from sqlalchemy import inspect
    inspector = inspect(connection)
    tables = inspector.get_table_names()
    
    # Drop existing foreign key constraints and recreate with CASCADE
    # For audit_logs table
    if 'audit_logs' in tables and 'users' in tables:
        try:
            op.drop_constraint('audit_logs_user_id_fkey', 'audit_logs', type_='foreignkey')
        except Exception:
            pass  # Constraint might not exist or have different name
        
        try:
            op.create_foreign_key(
                'audit_logs_user_id_fkey',
                'audit_logs',
                'users',
                ['user_id'],
                ['id'],
                ondelete='CASCADE'
            )
        except Exception:
            pass  # Foreign key might already exist
    
    # For admin_audit_logs table
    if 'admin_audit_logs' in tables and 'users' in tables:
        try:
            op.drop_constraint('admin_audit_logs_user_id_fkey', 'admin_audit_logs', type_='foreignkey')
        except Exception:
            pass  # Constraint might not exist or have different name
        
        try:
            op.create_foreign_key(
                'admin_audit_logs_user_id_fkey',
                'admin_audit_logs',
                'users',
                ['user_id'],
                ['id'],
                ondelete='CASCADE'
            )
        except Exception:
            pass  # Foreign key might already exist
    
    # For customer_audit_logs table
    if 'customer_audit_logs' in tables and 'users' in tables:
        try:
            op.drop_constraint('customer_audit_logs_user_id_fkey', 'customer_audit_logs', type_='foreignkey')
        except Exception:
            pass  # Constraint might not exist or have different name
        
        try:
            op.create_foreign_key(
                'customer_audit_logs_user_id_fkey',
                'customer_audit_logs',
                'users',
                ['user_id'],
                ['id'],
                ondelete='CASCADE'
            )
        except Exception:
            pass  # Foreign key might already exist


def downgrade() -> None:
    connection = op.get_bind()
    
    # Check if tables exist
    from sqlalchemy import inspect
    inspector = inspect(connection)
    tables = inspector.get_table_names()
    
    # Revert to non-CASCADE foreign keys
    # For audit_logs table
    if 'audit_logs' in tables and 'users' in tables:
        try:
            op.drop_constraint('audit_logs_user_id_fkey', 'audit_logs', type_='foreignkey')
        except Exception:
            pass
        
        try:
            op.create_foreign_key(
                'audit_logs_user_id_fkey',
                'audit_logs',
                'users',
                ['user_id'],
                ['id']
            )
        except Exception:
            pass  # Foreign key might already exist
    
    # For admin_audit_logs table
    if 'admin_audit_logs' in tables and 'users' in tables:
        try:
            op.drop_constraint('admin_audit_logs_user_id_fkey', 'admin_audit_logs', type_='foreignkey')
        except Exception:
            pass
        
        try:
            op.create_foreign_key(
                'admin_audit_logs_user_id_fkey',
                'admin_audit_logs',
                'users',
                ['user_id'],
                ['id']
            )
        except Exception:
            pass  # Foreign key might already exist
    
    # For customer_audit_logs table
    if 'customer_audit_logs' in tables and 'users' in tables:
        try:
            op.drop_constraint('customer_audit_logs_user_id_fkey', 'customer_audit_logs', type_='foreignkey')
        except Exception:
            pass
        
        try:
            op.create_foreign_key(
                'customer_audit_logs_user_id_fkey',
                'customer_audit_logs',
                'users',
                ['user_id'],
                ['id']
            )
        except Exception:
            pass  # Foreign key might already exist










