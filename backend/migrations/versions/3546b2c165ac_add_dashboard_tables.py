"""add_dashboard_tables

Revision ID: 3546b2c165ac
Revises: 339f59d93e3a
Create Date: 2025-12-23 10:50:42.835651

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '3546b2c165ac'
down_revision = '339f59d93e3a'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing tables
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    indexes = {}
    for table_name in ['vcenter_summaries', 'vcenter_alarm_counts', 'vm_performance_metrics', 'vm_top_talkers']:
        indexes[table_name] = [idx['name'] for idx in inspector.get_indexes(table_name)] if table_name in tables else []
    
    # vCenter summaries table (only if it doesn't exist)
    if 'vcenter_summaries' not in tables:
        op.create_table(
        'vcenter_summaries',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vcenter_id', sa.Integer(), nullable=False),
        sa.Column('cpu_total_ghz', sa.Float(), nullable=True),
        sa.Column('cpu_used_ghz', sa.Float(), nullable=True),
        sa.Column('cpu_free_ghz', sa.Float(), nullable=True),
        sa.Column('memory_total_gb', sa.Float(), nullable=True),
        sa.Column('memory_used_gb', sa.Float(), nullable=True),
        sa.Column('memory_free_gb', sa.Float(), nullable=True),
        sa.Column('storage_total_tb', sa.Float(), nullable=True),
        sa.Column('storage_used_tb', sa.Float(), nullable=True),
        sa.Column('storage_free_tb', sa.Float(), nullable=True),
        sa.Column('vms_total', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('vms_powered_on', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('vms_powered_off', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('vms_suspended', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('hosts_total', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('hosts_connected', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('hosts_disconnected', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('hosts_maintenance', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['vcenter_id'], ['vcenters.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
        if 'ix_vcenter_summaries_id' not in indexes.get('vcenter_summaries', []):
            op.create_index(op.f('ix_vcenter_summaries_id'), 'vcenter_summaries', ['id'], unique=False)
        if 'ix_vcenter_summaries_vcenter_id' not in indexes.get('vcenter_summaries', []):
            op.create_index(op.f('ix_vcenter_summaries_vcenter_id'), 'vcenter_summaries', ['vcenter_id'], unique=True)
        if 'ix_vcenter_summaries_updated_at' not in indexes.get('vcenter_summaries', []):
            op.create_index(op.f('ix_vcenter_summaries_updated_at'), 'vcenter_summaries', ['updated_at'], unique=False)
    
    # vCenter alarm counts table (only if it doesn't exist)
    if 'vcenter_alarm_counts' not in tables:
        op.create_table(
        'vcenter_alarm_counts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vcenter_id', sa.Integer(), nullable=False),
        sa.Column('critical_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('warning_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('info_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['vcenter_id'], ['vcenters.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
        if 'ix_vcenter_alarm_counts_id' not in indexes.get('vcenter_alarm_counts', []):
            op.create_index(op.f('ix_vcenter_alarm_counts_id'), 'vcenter_alarm_counts', ['id'], unique=False)
        if 'ix_vcenter_alarm_counts_vcenter_id' not in indexes.get('vcenter_alarm_counts', []):
            op.create_index(op.f('ix_vcenter_alarm_counts_vcenter_id'), 'vcenter_alarm_counts', ['vcenter_id'], unique=True)
        if 'ix_vcenter_alarm_counts_updated_at' not in indexes.get('vcenter_alarm_counts', []):
            op.create_index(op.f('ix_vcenter_alarm_counts_updated_at'), 'vcenter_alarm_counts', ['updated_at'], unique=False)
    
    # VM performance metrics table (only if it doesn't exist)
    if 'vm_performance_metrics' not in tables:
        op.create_table(
        'vm_performance_metrics',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vm_id', sa.Integer(), nullable=False),
        sa.Column('vcenter_id', sa.Integer(), nullable=False),
        sa.Column('hours', sa.Integer(), nullable=False),
        sa.Column('cpu_percent', sa.Float(), nullable=True),
        sa.Column('memory_percent', sa.Float(), nullable=True),
        sa.Column('network_mbps', sa.Float(), nullable=True),
        sa.Column('total_score', sa.Float(), nullable=True),
        sa.Column('calculated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['vm_id'], ['vms.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['vcenter_id'], ['vcenters.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
        if 'ix_vm_performance_metrics_id' not in indexes.get('vm_performance_metrics', []):
            op.create_index(op.f('ix_vm_performance_metrics_id'), 'vm_performance_metrics', ['id'], unique=False)
        if 'ix_vm_performance_metrics_vm_id' not in indexes.get('vm_performance_metrics', []):
            op.create_index(op.f('ix_vm_performance_metrics_vm_id'), 'vm_performance_metrics', ['vm_id'], unique=False)
        if 'ix_vm_performance_metrics_vcenter_id' not in indexes.get('vm_performance_metrics', []):
            op.create_index(op.f('ix_vm_performance_metrics_vcenter_id'), 'vm_performance_metrics', ['vcenter_id'], unique=False)
        if 'ix_vm_performance_metrics_hours' not in indexes.get('vm_performance_metrics', []):
            op.create_index(op.f('ix_vm_performance_metrics_hours'), 'vm_performance_metrics', ['hours'], unique=False)
        if 'ix_vm_performance_metrics_total_score' not in indexes.get('vm_performance_metrics', []):
            op.create_index(op.f('ix_vm_performance_metrics_total_score'), 'vm_performance_metrics', ['total_score'], unique=False)
        if 'ix_vm_performance_metrics_calculated_at' not in indexes.get('vm_performance_metrics', []):
            op.create_index(op.f('ix_vm_performance_metrics_calculated_at'), 'vm_performance_metrics', ['calculated_at'], unique=False)
        if 'idx_vm_perf_vcenter_hours' not in indexes.get('vm_performance_metrics', []):
            op.create_index('idx_vm_perf_vcenter_hours', 'vm_performance_metrics', ['vcenter_id', 'hours', 'calculated_at'], unique=False)
    
    # VM top talkers table (only if it doesn't exist)
    if 'vm_top_talkers' not in tables:
        op.create_table(
        'vm_top_talkers',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vm_id', sa.Integer(), nullable=False),
        sa.Column('vcenter_id', sa.Integer(), nullable=False),
        sa.Column('cpu_usage_mhz', sa.Float(), nullable=True),
        sa.Column('cpu_allocated_mhz', sa.Float(), nullable=True),
        sa.Column('cpu_percent', sa.Float(), nullable=True),
        sa.Column('memory_usage_mb', sa.Float(), nullable=True),
        sa.Column('memory_allocated_mb', sa.Float(), nullable=True),
        sa.Column('memory_percent', sa.Float(), nullable=True),
        sa.Column('disk_usage_gb', sa.Float(), nullable=True),
        sa.Column('disk_allocated_gb', sa.Float(), nullable=True),
        sa.Column('disk_percent', sa.Float(), nullable=True),
        sa.Column('network_received_mbps', sa.Float(), nullable=True),
        sa.Column('network_transmitted_mbps', sa.Float(), nullable=True),
        sa.Column('total_score', sa.Float(), nullable=True),
        sa.Column('calculated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['vm_id'], ['vms.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['vcenter_id'], ['vcenters.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
        if 'ix_vm_top_talkers_id' not in indexes.get('vm_top_talkers', []):
            op.create_index(op.f('ix_vm_top_talkers_id'), 'vm_top_talkers', ['id'], unique=False)
        if 'ix_vm_top_talkers_vm_id' not in indexes.get('vm_top_talkers', []):
            op.create_index(op.f('ix_vm_top_talkers_vm_id'), 'vm_top_talkers', ['vm_id'], unique=False)
        if 'ix_vm_top_talkers_vcenter_id' not in indexes.get('vm_top_talkers', []):
            op.create_index(op.f('ix_vm_top_talkers_vcenter_id'), 'vm_top_talkers', ['vcenter_id'], unique=False)
        if 'ix_vm_top_talkers_total_score' not in indexes.get('vm_top_talkers', []):
            op.create_index(op.f('ix_vm_top_talkers_total_score'), 'vm_top_talkers', ['total_score'], unique=False)
        if 'ix_vm_top_talkers_calculated_at' not in indexes.get('vm_top_talkers', []):
            op.create_index(op.f('ix_vm_top_talkers_calculated_at'), 'vm_top_talkers', ['calculated_at'], unique=False)
        if 'idx_top_talker_score' not in indexes.get('vm_top_talkers', []):
            op.create_index('idx_top_talker_score', 'vm_top_talkers', ['total_score', 'calculated_at'], unique=False)


def downgrade() -> None:
    op.drop_index('idx_top_talker_score', table_name='vm_top_talkers')
    op.drop_index(op.f('ix_vm_top_talkers_calculated_at'), table_name='vm_top_talkers')
    op.drop_index(op.f('ix_vm_top_talkers_total_score'), table_name='vm_top_talkers')
    op.drop_index(op.f('ix_vm_top_talkers_vcenter_id'), table_name='vm_top_talkers')
    op.drop_index(op.f('ix_vm_top_talkers_vm_id'), table_name='vm_top_talkers')
    op.drop_index(op.f('ix_vm_top_talkers_id'), table_name='vm_top_talkers')
    op.drop_table('vm_top_talkers')
    
    op.drop_index('idx_vm_perf_vcenter_hours', table_name='vm_performance_metrics')
    op.drop_index(op.f('ix_vm_performance_metrics_calculated_at'), table_name='vm_performance_metrics')
    op.drop_index(op.f('ix_vm_performance_metrics_total_score'), table_name='vm_performance_metrics')
    op.drop_index(op.f('ix_vm_performance_metrics_hours'), table_name='vm_performance_metrics')
    op.drop_index(op.f('ix_vm_performance_metrics_vcenter_id'), table_name='vm_performance_metrics')
    op.drop_index(op.f('ix_vm_performance_metrics_vm_id'), table_name='vm_performance_metrics')
    op.drop_index(op.f('ix_vm_performance_metrics_id'), table_name='vm_performance_metrics')
    op.drop_table('vm_performance_metrics')
    
    op.drop_index(op.f('ix_vcenter_alarm_counts_updated_at'), table_name='vcenter_alarm_counts')
    op.drop_index(op.f('ix_vcenter_alarm_counts_vcenter_id'), table_name='vcenter_alarm_counts')
    op.drop_index(op.f('ix_vcenter_alarm_counts_id'), table_name='vcenter_alarm_counts')
    op.drop_table('vcenter_alarm_counts')
    
    op.drop_index(op.f('ix_vcenter_summaries_updated_at'), table_name='vcenter_summaries')
    op.drop_index(op.f('ix_vcenter_summaries_vcenter_id'), table_name='vcenter_summaries')
    op.drop_index(op.f('ix_vcenter_summaries_id'), table_name='vcenter_summaries')
    op.drop_table('vcenter_summaries')
