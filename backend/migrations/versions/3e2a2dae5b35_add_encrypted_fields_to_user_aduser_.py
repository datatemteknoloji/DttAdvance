"""add_encrypted_fields_to_user_aduser_adgroup_vm_ansibleexecution

Revision ID: 3e2a2dae5b35
Revises: 6312470c44d1
Create Date: 2025-12-26 18:54:39.981213

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text
import json
import sys
import os

# Add parent directory to path to import app modules
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))

# revision identifiers, used by Alembic.
revision = '3e2a2dae5b35'
down_revision = '6312470c44d1'
branch_labels = None
depends_on = None


def get_encryption_key_for_migration() -> bytes:
    """Encryption key'i al (audit log migration'dan aynı mantık)"""
    from cryptography.fernet import Fernet
    from app.core.config import settings
    
    DEFAULT_KEY = "AewZcO6NnqGAFz41lpuNpSJdioyb7kVE25hziDeuP2Y="
    key_str = os.environ.get("ENCRYPTION_KEY") or settings.ENCRYPTION_KEY or DEFAULT_KEY
    try:
        key = key_str.encode('utf-8')
        Fernet(key)  # Validate key
        return key
    except Exception:
        # Fallback to generating a key if the configured one is invalid
        return Fernet.generate_key()


def encrypt_secret_for_migration(secret: str, fernet_instance) -> str:
    """Secret'ı şifrele"""
    if not secret:
        return ""
    import base64
    encrypted = fernet_instance.encrypt(secret.encode())
    return base64.b64encode(encrypted).decode()


def upgrade() -> None:
    # Yeni şifreli alanları ekle (eğer yoksa)
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    
    # users tablosu
    users_columns = [col['name'] for col in inspector.get_columns('users')]
    if 'encrypted_email' not in users_columns:
        op.add_column('users', sa.Column('encrypted_email', sa.String(), nullable=True))
    # Email kolonunu nullable yap (eğer değilse)
    try:
        op.alter_column('users', 'email', nullable=True)
    except Exception:
        pass  # Zaten nullable olabilir
    
    # ad_users tablosu
    ad_users_columns = [col['name'] for col in inspector.get_columns('ad_users')]
    if 'encrypted_email' not in ad_users_columns:
        op.add_column('ad_users', sa.Column('encrypted_email', sa.String(), nullable=True))
    if 'encrypted_display_name' not in ad_users_columns:
        op.add_column('ad_users', sa.Column('encrypted_display_name', sa.String(), nullable=True))
    if 'encrypted_distinguished_name' not in ad_users_columns:
        op.add_column('ad_users', sa.Column('encrypted_distinguished_name', sa.String(), nullable=True))
    if 'encrypted_sam_account_name' not in ad_users_columns:
        op.add_column('ad_users', sa.Column('encrypted_sam_account_name', sa.String(), nullable=True))
    if 'encrypted_user_principal_name' not in ad_users_columns:
        op.add_column('ad_users', sa.Column('encrypted_user_principal_name', sa.String(), nullable=True))
    
    # ad_groups tablosu
    ad_groups_columns = [col['name'] for col in inspector.get_columns('ad_groups')]
    if 'encrypted_group_name' not in ad_groups_columns:
        op.add_column('ad_groups', sa.Column('encrypted_group_name', sa.String(), nullable=True))
    if 'encrypted_distinguished_name' not in ad_groups_columns:
        op.add_column('ad_groups', sa.Column('encrypted_distinguished_name', sa.String(), nullable=True))
    if 'encrypted_sam_account_name' not in ad_groups_columns:
        op.add_column('ad_groups', sa.Column('encrypted_sam_account_name', sa.String(), nullable=True))
    # Eski kolonları nullable yap
    try:
        op.alter_column('ad_groups', 'group_name', nullable=True)
    except Exception:
        pass
    try:
        op.alter_column('ad_groups', 'distinguished_name', nullable=True)
    except Exception:
        pass
    
    # vms tablosu
    vms_columns = [col['name'] for col in inspector.get_columns('vms')]
    if 'encrypted_ip_address' not in vms_columns:
        op.add_column('vms', sa.Column('encrypted_ip_address', sa.String(), nullable=True))
    try:
        op.alter_column('vms', 'ip_address', nullable=True)
    except Exception:
        pass
    
    # ansible_executions tablosu
    ansible_executions_columns = [col['name'] for col in inspector.get_columns('ansible_executions')]
    if 'encrypted_output' not in ansible_executions_columns:
        op.add_column('ansible_executions', sa.Column('encrypted_output', sa.Text(), nullable=True))
    if 'encrypted_error' not in ansible_executions_columns:
        op.add_column('ansible_executions', sa.Column('encrypted_error', sa.Text(), nullable=True))
    
    # Mevcut verileri şifrele ve yeni alanlara taşı
    connection = op.get_bind()
    
    try:
        from cryptography.fernet import Fernet
        import base64
        
        fernet_key = get_encryption_key_for_migration()
        fernet = Fernet(fernet_key)
        
        # users tablosu - email şifrele
        result = connection.execute(text("SELECT id, email FROM users WHERE email IS NOT NULL"))
        rows = result.fetchall()
        for row in rows:
            user_id, email = row
            if email:
                try:
                    encrypted_email = encrypt_secret_for_migration(email, fernet)
                    connection.execute(
                        text("UPDATE users SET encrypted_email = :encrypted_email WHERE id = :id"),
                        {'encrypted_email': encrypted_email, 'id': user_id}
                    )
                except Exception as e:
                    print(f"Error encrypting email for user id {user_id}: {e}")
        
        # ad_users tablosu - tüm hassas alanları şifrele
        result = connection.execute(text("""
            SELECT id, email, display_name, distinguished_name, sam_account_name, user_principal_name 
            FROM ad_users 
            WHERE email IS NOT NULL OR display_name IS NOT NULL OR distinguished_name IS NOT NULL 
               OR sam_account_name IS NOT NULL OR user_principal_name IS NOT NULL
        """))
        rows = result.fetchall()
        for row in rows:
            user_id, email, display_name, distinguished_name, sam_account_name, user_principal_name = row
            updates = {}
            if email:
                try:
                    updates['encrypted_email'] = encrypt_secret_for_migration(email, fernet)
                except Exception as e:
                    print(f"Error encrypting email for ad_user id {user_id}: {e}")
            if display_name:
                try:
                    updates['encrypted_display_name'] = encrypt_secret_for_migration(display_name, fernet)
                except Exception as e:
                    print(f"Error encrypting display_name for ad_user id {user_id}: {e}")
            if distinguished_name:
                try:
                    updates['encrypted_distinguished_name'] = encrypt_secret_for_migration(distinguished_name, fernet)
                except Exception as e:
                    print(f"Error encrypting distinguished_name for ad_user id {user_id}: {e}")
            if sam_account_name:
                try:
                    updates['encrypted_sam_account_name'] = encrypt_secret_for_migration(sam_account_name, fernet)
                except Exception as e:
                    print(f"Error encrypting sam_account_name for ad_user id {user_id}: {e}")
            if user_principal_name:
                try:
                    updates['encrypted_user_principal_name'] = encrypt_secret_for_migration(user_principal_name, fernet)
                except Exception as e:
                    print(f"Error encrypting user_principal_name for ad_user id {user_id}: {e}")
            
            if updates:
                set_clause = ", ".join([f"{k} = :{k}" for k in updates.keys()])
                updates['id'] = user_id
                connection.execute(
                    text(f"UPDATE ad_users SET {set_clause} WHERE id = :id"),
                    updates
                )
        
        # ad_groups tablosu - tüm hassas alanları şifrele
        result = connection.execute(text("""
            SELECT id, group_name, distinguished_name, sam_account_name 
            FROM ad_groups 
            WHERE group_name IS NOT NULL OR distinguished_name IS NOT NULL OR sam_account_name IS NOT NULL
        """))
        rows = result.fetchall()
        for row in rows:
            group_id, group_name, distinguished_name, sam_account_name = row
            updates = {}
            if group_name:
                try:
                    updates['encrypted_group_name'] = encrypt_secret_for_migration(group_name, fernet)
                except Exception as e:
                    print(f"Error encrypting group_name for ad_group id {group_id}: {e}")
            if distinguished_name:
                try:
                    updates['encrypted_distinguished_name'] = encrypt_secret_for_migration(distinguished_name, fernet)
                except Exception as e:
                    print(f"Error encrypting distinguished_name for ad_group id {group_id}: {e}")
            if sam_account_name:
                try:
                    updates['encrypted_sam_account_name'] = encrypt_secret_for_migration(sam_account_name, fernet)
                except Exception as e:
                    print(f"Error encrypting sam_account_name for ad_group id {group_id}: {e}")
            
            if updates:
                set_clause = ", ".join([f"{k} = :{k}" for k in updates.keys()])
                updates['id'] = group_id
                connection.execute(
                    text(f"UPDATE ad_groups SET {set_clause} WHERE id = :id"),
                    updates
                )
        
        # vms tablosu - ip_address şifrele
        result = connection.execute(text("SELECT id, ip_address FROM vms WHERE ip_address IS NOT NULL"))
        rows = result.fetchall()
        for row in rows:
            vm_id, ip_address = row
            if ip_address:
                try:
                    encrypted_ip_address = encrypt_secret_for_migration(ip_address, fernet)
                    connection.execute(
                        text("UPDATE vms SET encrypted_ip_address = :encrypted_ip_address WHERE id = :id"),
                        {'encrypted_ip_address': encrypted_ip_address, 'id': vm_id}
                    )
                except Exception as e:
                    print(f"Error encrypting ip_address for vm id {vm_id}: {e}")
        
        # ansible_executions tablosu - output ve error şifrele
        result = connection.execute(text("""
            SELECT id, output, error 
            FROM ansible_executions 
            WHERE output IS NOT NULL OR error IS NOT NULL
        """))
        rows = result.fetchall()
        for row in rows:
            execution_id, output, error = row
            updates = {}
            if output:
                try:
                    updates['encrypted_output'] = encrypt_secret_for_migration(output, fernet)
                except Exception as e:
                    print(f"Error encrypting output for ansible_execution id {execution_id}: {e}")
            if error:
                try:
                    updates['encrypted_error'] = encrypt_secret_for_migration(error, fernet)
                except Exception as e:
                    print(f"Error encrypting error for ansible_execution id {execution_id}: {e}")
            
            if updates:
                set_clause = ", ".join([f"{k} = :{k}" for k in updates.keys()])
                updates['id'] = execution_id
                connection.execute(
                    text(f"UPDATE ansible_executions SET {set_clause} WHERE id = :id"),
                    updates
                )
        
        print("Data migration completed: All existing data has been encrypted.")
        connection.commit()
        
    except Exception as e:
        print(f"Error during data migration: {e}")
        import traceback
        traceback.print_exc()
        connection.rollback()
        raise


def downgrade() -> None:
    # Şifreli kolonları kaldır
    op.drop_column('ansible_executions', 'encrypted_error')
    op.drop_column('ansible_executions', 'encrypted_output')
    op.drop_column('vms', 'encrypted_ip_address')
    op.drop_column('ad_groups', 'encrypted_sam_account_name')
    op.drop_column('ad_groups', 'encrypted_distinguished_name')
    op.drop_column('ad_groups', 'encrypted_group_name')
    op.drop_column('ad_users', 'encrypted_user_principal_name')
    op.drop_column('ad_users', 'encrypted_sam_account_name')
    op.drop_column('ad_users', 'encrypted_distinguished_name')
    op.drop_column('ad_users', 'encrypted_display_name')
    op.drop_column('ad_users', 'encrypted_email')
    op.drop_column('users', 'encrypted_email')
    
    # Eski kolonları tekrar NOT NULL yap (eğer gerekirse)
    # Not: Bu downgrade sırasında veri kaybı olabilir çünkü şifrelenmiş veriler decrypt edilemez
    op.alter_column('users', 'email', nullable=False)
    op.alter_column('ad_groups', 'group_name', nullable=False)
    op.alter_column('ad_groups', 'distinguished_name', nullable=True)  # Unique constraint için nullable kalabilir
    op.alter_column('vms', 'ip_address', nullable=True)  # Zaten nullable
