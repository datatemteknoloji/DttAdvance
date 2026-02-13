"""ensure_system_problems_table

Revision ID: 20260211_180500
Revises: 20260211_175500
Create Date: 2026-02-11 18:05:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '20260211_180500'
down_revision = '20260211_175500'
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
                AND table_name = 'system_problems'
            );
        """)
    )
    
    if table_check.scalar():
        # Table already exists, skip
        return
    
    # Create ProblemType enum if it doesn't exist
    enum_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_type WHERE typname = 'problemtype'
            );
        """)
    )
    
    if not enum_check.scalar():
        op.execute("CREATE TYPE problemtype AS ENUM ('high_cpu_usage', 'high_memory_usage', 'vm_powered_off', 'no_ip_address')")
    
    # Create ProblemStatus enum if it doesn't exist
    enum_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_type WHERE typname = 'problemstatus'
            );
        """)
    )
    
    if not enum_check.scalar():
        op.execute("CREATE TYPE problemstatus AS ENUM ('active', 'resolved', 'acknowledged')")
    
    # Check if referenced tables exist
    vms_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'vms'
            );
        """)
    )
    vms_exists = vms_check.scalar()
    
    users_check = connection.execute(
        sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = 'users'
            );
        """)
    )
    users_exists = users_check.scalar()
    
    # Create table
    op.create_table(
        'system_problems',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('problem_type', postgresql.ENUM('high_cpu_usage', 'high_memory_usage', 'vm_powered_off', 'no_ip_address', name='problemtype', create_type=False), nullable=False),
        sa.Column('vm_id', sa.Integer(), nullable=True),
        sa.Column('severity', sa.String(), nullable=False, server_default='medium'),
        sa.Column('status', postgresql.ENUM('active', 'resolved', 'acknowledged', name='problemstatus', create_type=False), nullable=False, server_default='active'),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('problem_metadata', postgresql.JSON(), nullable=True),
        sa.Column('acknowledged_by', sa.Integer(), nullable=True),
        sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create indexes
    op.create_index('ix_system_problems_id', 'system_problems', ['id'], unique=False)
    op.create_index('ix_system_problems_status', 'system_problems', ['status'], unique=False)
    op.create_index('ix_system_problems_vm_id', 'system_problems', ['vm_id'], unique=False)
    op.create_index('ix_system_problems_created_at', 'system_problems', ['created_at'], unique=False)
    
    # Create foreign keys if referenced tables exist
    if vms_exists:
        try:
            op.create_foreign_key(
                'fk_system_problems_vm_id',
                'system_problems',
                'vms',
                ['vm_id'],
                ['id'],
                ondelete='SET NULL'
            )
        except Exception:
            pass  # Foreign key might already exist
    
    if users_exists:
        try:
            op.create_foreign_key(
                'fk_system_problems_acknowledged_by',
                'system_problems',
                'users',
                ['acknowledged_by'],
                ['id'],
                ondelete='SET NULL'
            )
        except Exception:
            pass  # Foreign key might already exist


def downgrade() -> None:
    # Drop foreign keys
    try:
        op.drop_constraint('fk_system_problems_acknowledged_by', 'system_problems', type_='foreignkey')
    except Exception:
        pass
    
    try:
        op.drop_constraint('fk_system_problems_vm_id', 'system_problems', type_='foreignkey')
    except Exception:
        pass
    
    # Drop indexes
    try:
        op.drop_index('ix_system_problems_created_at', table_name='system_problems')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_system_problems_vm_id', table_name='system_problems')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_system_problems_status', table_name='system_problems')
    except Exception:
        pass
    
    try:
        op.drop_index('ix_system_problems_id', table_name='system_problems')
    except Exception:
        pass
    
    # Drop table
    try:
        op.drop_table('system_problems')
    except Exception:
        pass
    
    # Drop enums (only if no other tables use them)
    try:
        op.execute("DROP TYPE IF EXISTS problemstatus")
    except Exception:
        pass
    
    try:
        op.execute("DROP TYPE IF EXISTS problemtype")
    except Exception:
        pass

