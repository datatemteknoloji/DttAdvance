"""remove vm_id unique add composite unique

Revision ID: remove_vm_id_unique_composite
Revises: add_user_preferences
Create Date: 2025-01-02 16:22:14.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'remove_vm_id_unique_composite'
down_revision = 'add_user_preferences'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Connection'ı al ve raw SQL ile index/constraint kontrolü yap
    connection = op.get_bind()
    
    # 1. Mevcut vm_id unique index'ini kaldır (varsa)
    # PostgreSQL'de unique index zaten constraint görevi görür
    try:
        # Index'in var olup olmadığını kontrol et
        result = connection.execute(sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_indexes 
                WHERE tablename = 'vms' AND indexname = 'ix_vms_vm_id'
            )
        """))
        index_exists = result.scalar()
        
        if index_exists:
            op.drop_index('ix_vms_vm_id', table_name='vms')
    except Exception:
        # Index yoksa veya başka bir sorun varsa devam et
        pass
    
    # 2. Unique constraint'i kaldır (eğer ayrı bir constraint varsa)
    # PostgreSQL'de UniqueConstraint genellikle {table}_{column}_key formatında olur
    try:
        result = connection.execute(sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_constraint 
                WHERE conname = 'vms_vm_id_key' AND conrelid = 'vms'::regclass
            )
        """))
        constraint_exists = result.scalar()
        
        if constraint_exists:
            op.drop_constraint('vms_vm_id_key', 'vms', type_='unique')
    except Exception:
        # Constraint yoksa devam et
        pass
    
    # 3. vm_id için non-unique index ekle (performans için)
    # Index zaten varsa (non-unique olarak) oluşturma
    try:
        result = connection.execute(sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_indexes 
                WHERE tablename = 'vms' AND indexname = 'ix_vms_vm_id'
            )
        """))
        index_exists = result.scalar()
        
        if not index_exists:
            op.create_index('ix_vms_vm_id', 'vms', ['vm_id'], unique=False)
    except Exception:
        pass
    
    # 4. Composite unique constraint ekle (vcenter_id, vm_id)
    # Bu, farklı vCenter'larda aynı VM ID'ye sahip VM'lerin olmasına izin verir
    try:
        result = connection.execute(sa.text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_indexes 
                WHERE tablename = 'vms' AND indexname = 'idx_vm_vcenter_vm_id_unique'
            )
        """))
        composite_index_exists = result.scalar()
        
        if not composite_index_exists:
            op.create_index(
                'idx_vm_vcenter_vm_id_unique',
                'vms',
                ['vcenter_id', 'vm_id'],
                unique=True
            )
    except Exception:
        pass


def downgrade() -> None:
    # 1. Composite unique constraint'i kaldır
    op.drop_index('idx_vm_vcenter_vm_id_unique', table_name='vms')
    
    # 2. Non-unique index'i kaldır
    op.drop_index('ix_vms_vm_id', table_name='vms')
    
    # 3. Eski unique constraint'i geri ekle
    op.create_index('ix_vms_vm_id', 'vms', ['vm_id'], unique=True)

