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
    
    # Drop existing foreign key constraints and recreate with CASCADE
    # For audit_logs table
    try:
        op.drop_constraint('audit_logs_user_id_fkey', 'audit_logs', type_='foreignkey')
    except Exception:
        pass  # Constraint might not exist or have different name
    
    op.create_foreign_key(
        'audit_logs_user_id_fkey',
        'audit_logs',
        'users',
        ['user_id'],
        ['id'],
        ondelete='CASCADE'
    )
    
    # For admin_audit_logs table
    try:
        op.drop_constraint('admin_audit_logs_user_id_fkey', 'admin_audit_logs', type_='foreignkey')
    except Exception:
        pass  # Constraint might not exist or have different name
    
    op.create_foreign_key(
        'admin_audit_logs_user_id_fkey',
        'admin_audit_logs',
        'users',
        ['user_id'],
        ['id'],
        ondelete='CASCADE'
    )
    
    # For customer_audit_logs table
    try:
        op.drop_constraint('customer_audit_logs_user_id_fkey', 'customer_audit_logs', type_='foreignkey')
    except Exception:
        pass  # Constraint might not exist or have different name
    
    op.create_foreign_key(
        'customer_audit_logs_user_id_fkey',
        'customer_audit_logs',
        'users',
        ['user_id'],
        ['id'],
        ondelete='CASCADE'
    )


def downgrade() -> None:
    connection = op.get_bind()
    
    # Revert to non-CASCADE foreign keys
    # For audit_logs table
    try:
        op.drop_constraint('audit_logs_user_id_fkey', 'audit_logs', type_='foreignkey')
    except Exception:
        pass
    
    op.create_foreign_key(
        'audit_logs_user_id_fkey',
        'audit_logs',
        'users',
        ['user_id'],
        ['id']
    )
    
    # For admin_audit_logs table
    try:
        op.drop_constraint('admin_audit_logs_user_id_fkey', 'admin_audit_logs', type_='foreignkey')
    except Exception:
        pass
    
    op.create_foreign_key(
        'admin_audit_logs_user_id_fkey',
        'admin_audit_logs',
        'users',
        ['user_id'],
        ['id']
    )
    
    # For customer_audit_logs table
    try:
        op.drop_constraint('customer_audit_logs_user_id_fkey', 'customer_audit_logs', type_='foreignkey')
    except Exception:
        pass
    
    op.create_foreign_key(
        'customer_audit_logs_user_id_fkey',
        'customer_audit_logs',
        'users',
        ['user_id'],
        ['id']
    )










