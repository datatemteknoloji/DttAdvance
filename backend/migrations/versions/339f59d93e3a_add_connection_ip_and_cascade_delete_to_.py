"""add_connection_ip_and_cascade_delete_to_vcenter

Revision ID: 339f59d93e3a
Revises: 65bf9139df78
Create Date: 2025-12-22 10:40:37.496028

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '339f59d93e3a'
down_revision = '65bf9139df78'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. connection_ip alanını ekle (only if it doesn't exist)
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Check if vcenters table exists
    if 'vcenters' not in tables:
        # Table doesn't exist, skip migration
        return
    
    columns = [col['name'] for col in inspector.get_columns('vcenters')]
    
    if 'connection_ip' not in columns:
        try:
            op.add_column('vcenters', sa.Column('connection_ip', sa.String(), nullable=True))
        except Exception:
            pass  # Column might already exist
    
    # 2. Mevcut hostname'ler IP ise connection_ip'ye kopyala
    try:
        op.execute(sa.text("""
            UPDATE vcenters 
            SET connection_ip = hostname 
            WHERE hostname ~ '^[0-9]{1,3}\\.[0-9]{1,3}\\.[0-9]{1,3}\\.[0-9]{1,3}$'
        """))
    except Exception:
        pass  # Update might fail if no vcenters exist
    
    # 3. Unique constraint ekle (hostname unique) - only if it doesn't exist
    indexes = [idx['name'] for idx in inspector.get_indexes('vcenters')]
    if 'idx_vcenter_hostname_unique' not in indexes:
        op.create_index('idx_vcenter_hostname_unique', 'vcenters', ['hostname'], unique=True)
    
    # 4. VM foreign key'de CASCADE delete ekle - only if needed
    # Check if vms table exists
    if 'vms' not in tables:
        # Table doesn't exist, skip foreign key operations
        return
    
    # Check if foreign key exists
    foreign_keys = [fk['name'] for fk in inspector.get_foreign_keys('vms')]
    if 'vms_vcenter_id_fkey' in foreign_keys:
        # Get foreign key details to check if CASCADE is already set
        for fk in inspector.get_foreign_keys('vms'):
            if fk['name'] == 'vms_vcenter_id_fkey':
                # If CASCADE is not set, drop and recreate
                if not fk.get('ondelete') == 'CASCADE':
                    op.drop_constraint('vms_vcenter_id_fkey', 'vms', type_='foreignkey')
                    op.create_foreign_key(
                        'vms_vcenter_id_fkey',
                        'vms', 'vcenters',
                        ['vcenter_id'], ['id'],
                        ondelete='CASCADE'
                    )
                break
    else:
        # Foreign key doesn't exist, create it with CASCADE
        op.create_foreign_key(
            'vms_vcenter_id_fkey',
            'vms', 'vcenters',
            ['vcenter_id'], ['id'],
            ondelete='CASCADE'
        )


def downgrade() -> None:
    # Foreign key'i geri al (CASCADE olmadan)
    op.drop_constraint('vms_vcenter_id_fkey', 'vms', type_='foreignkey')
    op.create_foreign_key(
        'vms_vcenter_id_fkey',
        'vms', 'vcenters',
        ['vcenter_id'], ['id']
    )
    
    # Unique constraint'i kaldır
    op.drop_index('idx_vcenter_hostname_unique', table_name='vcenters')
    
    # connection_ip alanını kaldır
    op.drop_column('vcenters', 'connection_ip')










