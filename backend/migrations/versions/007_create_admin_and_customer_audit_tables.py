"""Create separate admin and customer audit log tables

Revision ID: 007
Revises: 006
Create Date: 2025-11-27 15:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '007'
down_revision = '006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    # Check if admin_audit_logs table already exists
    result = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables 
            WHERE table_name = 'admin_audit_logs'
        );
    """))
    if result.scalar():
        # Tables already exist, skip migration
        return
    
    # Create admin_audit_logs table
    op.create_table(
        'admin_audit_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('resource_type', sa.String(), nullable=False),
        sa.Column('resource_id', sa.String(), nullable=True),
        sa.Column('details', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('ip_address', sa.String(), nullable=True),
        sa.Column('user_agent', sa.String(), nullable=True),
        sa.Column('timestamp', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_admin_audit_logs_id', 'admin_audit_logs', ['id'])
    op.create_index('ix_admin_audit_logs_action', 'admin_audit_logs', ['action'])
    op.create_index('ix_admin_audit_logs_timestamp', 'admin_audit_logs', ['timestamp'])
    
    # Create customer_audit_logs table
    op.create_table(
        'customer_audit_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('resource_type', sa.String(), nullable=False),
        sa.Column('resource_id', sa.String(), nullable=True),
        sa.Column('details', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('ip_address', sa.String(), nullable=True),
        sa.Column('user_agent', sa.String(), nullable=True),
        sa.Column('timestamp', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_customer_audit_logs_id', 'customer_audit_logs', ['id'])
    op.create_index('ix_customer_audit_logs_action', 'customer_audit_logs', ['action'])
    op.create_index('ix_customer_audit_logs_timestamp', 'customer_audit_logs', ['timestamp'])
    
    # Migrate existing data from audit_logs to appropriate tables
    # Admin logs: users with ADMIN role OR AD users with admin role
    op.execute("""
        INSERT INTO admin_audit_logs (user_id, action, resource_type, resource_id, details, ip_address, user_agent, timestamp)
        SELECT al.user_id, al.action, al.resource_type, al.resource_id, al.details, al.ip_address, al.user_agent, al.timestamp
        FROM audit_logs al
        LEFT JOIN users u ON al.user_id = u.id
        WHERE u.role = 'ADMIN' 
           OR al.user_id IS NULL
           OR al.user_id IN (
               SELECT (au.id + 1000000) 
               FROM ad_users au 
               WHERE au.user_role = 'ADMIN'
           )
    """)
    
    # Customer logs: users with CUSTOMER role OR AD users with customer role
    op.execute("""
        INSERT INTO customer_audit_logs (user_id, action, resource_type, resource_id, details, ip_address, user_agent, timestamp)
        SELECT al.user_id, al.action, al.resource_type, al.resource_id, al.details, al.ip_address, al.user_agent, al.timestamp
        FROM audit_logs al
        LEFT JOIN users u ON al.user_id = u.id
        WHERE u.role = 'CUSTOMER'
           OR al.user_id IN (
               SELECT (au.id + 1000000) 
               FROM ad_users au 
               WHERE au.user_role = 'CUSTOMER'
           )
           OR (al.user_id IS NULL AND al.details->>'username' IN (
               SELECT au.username 
               FROM ad_users au 
               WHERE au.user_role = 'CUSTOMER'
           ))
    """)


def downgrade() -> None:
    op.drop_index('ix_customer_audit_logs_timestamp', table_name='customer_audit_logs')
    op.drop_index('ix_customer_audit_logs_action', table_name='customer_audit_logs')
    op.drop_index('ix_customer_audit_logs_id', table_name='customer_audit_logs')
    op.drop_table('customer_audit_logs')
    
    op.drop_index('ix_admin_audit_logs_timestamp', table_name='admin_audit_logs')
    op.drop_index('ix_admin_audit_logs_action', table_name='admin_audit_logs')
    op.drop_index('ix_admin_audit_logs_id', table_name='admin_audit_logs')
    op.drop_table('admin_audit_logs')


