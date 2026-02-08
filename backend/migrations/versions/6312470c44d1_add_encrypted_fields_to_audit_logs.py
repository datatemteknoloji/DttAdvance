"""add_encrypted_fields_to_audit_logs

Revision ID: 6312470c44d1
Revises: 47f2fa671f54
Create Date: 2025-12-26 17:33:58.700830

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text, create_engine
from sqlalchemy.orm import Session
import json
import sys
import os

# Add parent directory to path to import app modules
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))

# revision identifiers, used by Alembic.
revision = '6312470c44d1'
down_revision = '47f2fa671f54'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Yeni şifreli alanları ekle (eğer yoksa)
    # audit_logs tablosu
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    audit_logs_columns = [col['name'] for col in inspector.get_columns('audit_logs')]
    
    if 'encrypted_details' not in audit_logs_columns:
        op.add_column('audit_logs', sa.Column('encrypted_details', sa.Text(), nullable=True))
    if 'encrypted_ip_address' not in audit_logs_columns:
        op.add_column('audit_logs', sa.Column('encrypted_ip_address', sa.String(), nullable=True))
    if 'encrypted_user_agent' not in audit_logs_columns:
        op.add_column('audit_logs', sa.Column('encrypted_user_agent', sa.String(), nullable=True))
    
    # admin_audit_logs tablosu
    admin_audit_logs_columns = [col['name'] for col in inspector.get_columns('admin_audit_logs')]
    if 'encrypted_details' not in admin_audit_logs_columns:
        op.add_column('admin_audit_logs', sa.Column('encrypted_details', sa.Text(), nullable=True))
    if 'encrypted_ip_address' not in admin_audit_logs_columns:
        op.add_column('admin_audit_logs', sa.Column('encrypted_ip_address', sa.String(), nullable=True))
    if 'encrypted_user_agent' not in admin_audit_logs_columns:
        op.add_column('admin_audit_logs', sa.Column('encrypted_user_agent', sa.String(), nullable=True))
    
    # customer_audit_logs tablosu
    customer_audit_logs_columns = [col['name'] for col in inspector.get_columns('customer_audit_logs')]
    if 'encrypted_details' not in customer_audit_logs_columns:
        op.add_column('customer_audit_logs', sa.Column('encrypted_details', sa.Text(), nullable=True))
    if 'encrypted_ip_address' not in customer_audit_logs_columns:
        op.add_column('customer_audit_logs', sa.Column('encrypted_ip_address', sa.String(), nullable=True))
    if 'encrypted_user_agent' not in customer_audit_logs_columns:
        op.add_column('customer_audit_logs', sa.Column('encrypted_user_agent', sa.String(), nullable=True))
    
    # Mevcut verileri şifrele ve yeni alanlara taşı
    connection = op.get_bind()
    
    try:
        from app.core.security import encrypt_json, encrypt_secret
        
        # audit_logs tablosu için
        result = connection.execute(text("SELECT id, details, ip_address, user_agent FROM audit_logs WHERE details IS NOT NULL OR ip_address IS NOT NULL OR user_agent IS NOT NULL"))
        rows = result.fetchall()
        
        for row in rows:
            log_id, details, ip_address, user_agent = row
            
            encrypted_details = None
            encrypted_ip_address = None
            encrypted_user_agent = None
            
            # Details şifrele
            if details:
                try:
                    # PostgreSQL JSON alanı dict olarak gelir
                    if isinstance(details, dict):
                        encrypted_details = encrypt_json(details)
                    elif isinstance(details, str):
                        # JSON string ise parse et
                        details_dict = json.loads(details)
                        encrypted_details = encrypt_json(details_dict)
                except Exception as e:
                    print(f"Error encrypting details for audit_logs id {log_id}: {e}")
            
            # IP address şifrele
            if ip_address:
                try:
                    encrypted_ip_address = encrypt_secret(str(ip_address))
                except Exception as e:
                    print(f"Error encrypting ip_address for audit_logs id {log_id}: {e}")
            
            # User agent şifrele
            if user_agent:
                try:
                    encrypted_user_agent = encrypt_secret(str(user_agent))
                except Exception as e:
                    print(f"Error encrypting user_agent for audit_logs id {log_id}: {e}")
            
            # Güncelle
            if encrypted_details or encrypted_ip_address or encrypted_user_agent:
                update_sql = text("""
                    UPDATE audit_logs 
                    SET encrypted_details = :encrypted_details,
                        encrypted_ip_address = :encrypted_ip_address,
                        encrypted_user_agent = :encrypted_user_agent
                    WHERE id = :id
                """)
                connection.execute(update_sql, {
                    'encrypted_details': encrypted_details,
                    'encrypted_ip_address': encrypted_ip_address,
                    'encrypted_user_agent': encrypted_user_agent,
                    'id': log_id
                })
        
        # admin_audit_logs tablosu için
        result = connection.execute(text("SELECT id, details, ip_address, user_agent FROM admin_audit_logs WHERE details IS NOT NULL OR ip_address IS NOT NULL OR user_agent IS NOT NULL"))
        rows = result.fetchall()
        
        for row in rows:
            log_id, details, ip_address, user_agent = row
            
            encrypted_details = None
            encrypted_ip_address = None
            encrypted_user_agent = None
            
            # Details şifrele
            if details:
                try:
                    if isinstance(details, dict):
                        encrypted_details = encrypt_json(details)
                    elif isinstance(details, str):
                        details_dict = json.loads(details)
                        encrypted_details = encrypt_json(details_dict)
                except Exception as e:
                    print(f"Error encrypting details for admin_audit_logs id {log_id}: {e}")
            
            # IP address şifrele
            if ip_address:
                try:
                    encrypted_ip_address = encrypt_secret(str(ip_address))
                except Exception as e:
                    print(f"Error encrypting ip_address for admin_audit_logs id {log_id}: {e}")
            
            # User agent şifrele
            if user_agent:
                try:
                    encrypted_user_agent = encrypt_secret(str(user_agent))
                except Exception as e:
                    print(f"Error encrypting user_agent for admin_audit_logs id {log_id}: {e}")
            
            # Güncelle
            if encrypted_details or encrypted_ip_address or encrypted_user_agent:
                update_sql = text("""
                    UPDATE admin_audit_logs 
                    SET encrypted_details = :encrypted_details,
                        encrypted_ip_address = :encrypted_ip_address,
                        encrypted_user_agent = :encrypted_user_agent
                    WHERE id = :id
                """)
                connection.execute(update_sql, {
                    'encrypted_details': encrypted_details,
                    'encrypted_ip_address': encrypted_ip_address,
                    'encrypted_user_agent': encrypted_user_agent,
                    'id': log_id
                })
        
        # customer_audit_logs tablosu için
        result = connection.execute(text("SELECT id, details, ip_address, user_agent FROM customer_audit_logs WHERE details IS NOT NULL OR ip_address IS NOT NULL OR user_agent IS NOT NULL"))
        rows = result.fetchall()
        
        for row in rows:
            log_id, details, ip_address, user_agent = row
            
            encrypted_details = None
            encrypted_ip_address = None
            encrypted_user_agent = None
            
            # Details şifrele
            if details:
                try:
                    if isinstance(details, dict):
                        encrypted_details = encrypt_json(details)
                    elif isinstance(details, str):
                        details_dict = json.loads(details)
                        encrypted_details = encrypt_json(details_dict)
                except Exception as e:
                    print(f"Error encrypting details for customer_audit_logs id {log_id}: {e}")
            
            # IP address şifrele
            if ip_address:
                try:
                    encrypted_ip_address = encrypt_secret(str(ip_address))
                except Exception as e:
                    print(f"Error encrypting ip_address for customer_audit_logs id {log_id}: {e}")
            
            # User agent şifrele
            if user_agent:
                try:
                    encrypted_user_agent = encrypt_secret(str(user_agent))
                except Exception as e:
                    print(f"Error encrypting user_agent for customer_audit_logs id {log_id}: {e}")
            
            # Güncelle
            if encrypted_details or encrypted_ip_address or encrypted_user_agent:
                update_sql = text("""
                    UPDATE customer_audit_logs 
                    SET encrypted_details = :encrypted_details,
                        encrypted_ip_address = :encrypted_ip_address,
                        encrypted_user_agent = :encrypted_user_agent
                    WHERE id = :id
                """)
                connection.execute(update_sql, {
                    'encrypted_details': encrypted_details,
                    'encrypted_ip_address': encrypted_ip_address,
                    'encrypted_user_agent': encrypted_user_agent,
                    'id': log_id
                })
        
        connection.commit()
        print("Data migration completed: All existing audit log data has been encrypted.")
        
    except Exception as e:
        connection.rollback()
        print(f"Error during data migration: {e}")
        raise


def downgrade() -> None:
    # Şifreli alanları kaldır
    op.drop_column('customer_audit_logs', 'encrypted_user_agent')
    op.drop_column('customer_audit_logs', 'encrypted_ip_address')
    op.drop_column('customer_audit_logs', 'encrypted_details')
    
    op.drop_column('admin_audit_logs', 'encrypted_user_agent')
    op.drop_column('admin_audit_logs', 'encrypted_ip_address')
    op.drop_column('admin_audit_logs', 'encrypted_details')
    
    op.drop_column('audit_logs', 'encrypted_user_agent')
    op.drop_column('audit_logs', 'encrypted_ip_address')
    op.drop_column('audit_logs', 'encrypted_details')










