"""Initial migration

Revision ID: 001
Revises: 
Create Date: 2024-01-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import logging

logger = logging.getLogger(__name__)

# revision identifiers, used by Alembic.
revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create enum types if they don't exist (using raw SQL to avoid SQLAlchemy issues)
    connection = op.get_bind()
    connection.execute(sa.text("DO $$ BEGIN CREATE TYPE userrole AS ENUM ('ADMIN', 'CUSTOMER'); EXCEPTION WHEN duplicate_object THEN null; END $$;"))
    connection.execute(sa.text("DO $$ BEGIN CREATE TYPE powerstate AS ENUM ('POWERED_ON', 'POWERED_OFF', 'SUSPENDED', 'UNKNOWN'); EXCEPTION WHEN duplicate_object THEN null; END $$;"))
    connection.execute(sa.text("DO $$ BEGIN CREATE TYPE executionstatus AS ENUM ('PENDING', 'RUNNING', 'SUCCESS', 'FAILED', 'CANCELLED'); EXCEPTION WHEN duplicate_object THEN null; END $$;"))
    connection.commit()
    
    # Check if users table already exists - if so, skip table creation
    result = connection.execute(sa.text("SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'users');"))
    if result.scalar():
        logger.info("Users table already exists, skipping table creation in migration 001")
        return
    
    # Users table - use postgresql.ENUM with create_type=False to prevent SQLAlchemy from trying to create the type
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('email', sa.String(), nullable=False),
        sa.Column('hashed_password', sa.String(), nullable=False),
        sa.Column('role', postgresql.ENUM('ADMIN', 'CUSTOMER', name='userrole', create_type=False), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=True),
        sa.Column('customer_id', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_users_id'), 'users', ['id'], unique=False)
    op.create_index(op.f('ix_users_username'), 'users', ['username'], unique=True)
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
    
    # vCenters table
    op.create_table(
        'vcenters',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('environment_name', sa.String(), nullable=False),
        sa.Column('hostname', sa.String(), nullable=False),
        sa.Column('port', sa.Integer(), nullable=True),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('encrypted_password', sa.String(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=True),
        sa.Column('last_sync', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_vcenters_id'), 'vcenters', ['id'], unique=False)
    op.create_index(op.f('ix_vcenters_environment_name'), 'vcenters', ['environment_name'], unique=False)
    
    # VMs table
    op.create_table(
        'vms',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vcenter_id', sa.Integer(), nullable=False),
        sa.Column('vm_id', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('ip_address', sa.String(), nullable=True),
        sa.Column('power_state', postgresql.ENUM('POWERED_ON', 'POWERED_OFF', 'SUSPENDED', 'UNKNOWN', name='powerstate', create_type=False), nullable=True),
        sa.Column('cpu_count', sa.Integer(), nullable=True),
        sa.Column('memory_mb', sa.Integer(), nullable=True),
        sa.Column('os_version', sa.String(), nullable=True),
        sa.Column('tags', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('metadata', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('last_sync', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['vcenter_id'], ['vcenters.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('vm_id')
    )
    op.create_index(op.f('ix_vms_id'), 'vms', ['id'], unique=False)
    op.create_index(op.f('ix_vms_vm_id'), 'vms', ['vm_id'], unique=True)
    op.create_index(op.f('ix_vms_name'), 'vms', ['name'], unique=False)
    
    # Audit logs table
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('resource_type', sa.String(), nullable=False),
        sa.Column('resource_id', sa.String(), nullable=True),
        sa.Column('details', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('ip_address', sa.String(), nullable=True),
        sa.Column('user_agent', sa.String(), nullable=True),
        sa.Column('timestamp', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_logs_id'), 'audit_logs', ['id'], unique=False)
    op.create_index(op.f('ix_audit_logs_action'), 'audit_logs', ['action'], unique=False)
    op.create_index(op.f('ix_audit_logs_timestamp'), 'audit_logs', ['timestamp'], unique=False)
    
    # Ansible scripts table
    op.create_table(
        'ansible_scripts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('playbook_content', sa.Text(), nullable=False),
        sa.Column('requires_root', sa.Boolean(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ansible_scripts_id'), 'ansible_scripts', ['id'], unique=False)
    
    # Ansible executions table
    op.create_table(
        'ansible_executions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('script_id', sa.Integer(), nullable=False),
        sa.Column('executed_by', sa.Integer(), nullable=False),
        sa.Column('target_vms', postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column('become_user', sa.String(), nullable=True),
        sa.Column('become_password', sa.String(), nullable=True),
        sa.Column('status', postgresql.ENUM('PENDING', 'RUNNING', 'SUCCESS', 'FAILED', 'CANCELLED', name='executionstatus', create_type=False), nullable=True),
        sa.Column('output', sa.Text(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['script_id'], ['ansible_scripts.id'], ),
        sa.ForeignKeyConstraint(['executed_by'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ansible_executions_id'), 'ansible_executions', ['id'], unique=False)


def downgrade() -> None:
    op.drop_table('ansible_executions')
    op.drop_table('ansible_scripts')
    op.drop_table('audit_logs')
    op.drop_table('vms')
    op.drop_table('vcenters')
    op.drop_table('users')

