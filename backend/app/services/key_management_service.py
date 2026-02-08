"""
Key Management Service
Encryption key versioning, rotation, and management
"""
from typing import Optional, List, Dict
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import and_
from cryptography.fernet import Fernet
import base64
import secrets
import hashlib
from app.models.encryption_key import EncryptionKey
from app.core.logging import get_logger
from app.core.audit import AuditService

logger = get_logger(__name__)


class KeyManagementService:
    """Key Management Service for encryption key versioning and rotation"""
    
    @staticmethod
    def generate_key_id() -> str:
        """Generate a unique key ID"""
        return f"key_{secrets.token_urlsafe(16)}"
    
    @staticmethod
    def generate_fernet_key() -> bytes:
        """Generate a new Fernet encryption key"""
        return Fernet.generate_key()
    
    @staticmethod
    def encrypt_key_with_master(master_key: bytes, fernet_key: bytes) -> str:
        """Encrypt a Fernet key with master key (for storage)"""
        f = Fernet(master_key)
        encrypted = f.encrypt(fernet_key)
        return base64.b64encode(encrypted).decode()
    
    @staticmethod
    def decrypt_key_with_master(master_key: bytes, encrypted_key: str) -> bytes:
        """Decrypt a Fernet key with master key"""
        f = Fernet(master_key)
        decrypted = f.decrypt(base64.b64decode(encrypted_key.encode()))
        return decrypted
    
    @staticmethod
    def get_active_key(db: Session, master_key: bytes) -> Optional[EncryptionKey]:
        """Get the currently active encryption key"""
        key = db.query(EncryptionKey).filter(
            and_(
                EncryptionKey.is_active == True,
                EncryptionKey.is_deprecated == False
            )
        ).order_by(EncryptionKey.created_at.desc()).first()
        
        return key
    
    @staticmethod
    def get_key_by_id(db: Session, key_id: str) -> Optional[EncryptionKey]:
        """Get encryption key by key_id"""
        return db.query(EncryptionKey).filter(EncryptionKey.key_id == key_id).first()
    
    @staticmethod
    def get_key_by_version(db: Session, version: int) -> Optional[EncryptionKey]:
        """Get encryption key by version"""
        return db.query(EncryptionKey).filter(EncryptionKey.key_version == version).first()
    
    @staticmethod
    def get_all_keys(db: Session) -> List[EncryptionKey]:
        """Get all encryption keys"""
        return db.query(EncryptionKey).order_by(EncryptionKey.created_at.desc()).all()
    
    @staticmethod
    def get_deprecated_keys(db: Session) -> List[EncryptionKey]:
        """Get all deprecated keys (for decryption only)"""
        return db.query(EncryptionKey).filter(
            EncryptionKey.is_deprecated == True
        ).order_by(EncryptionKey.deprecated_at.desc()).all()
    
    @staticmethod
    def create_key(
        db: Session,
        master_key: bytes,
        created_by: Optional[int] = None,
        description: Optional[str] = None
    ) -> EncryptionKey:
        """Create a new encryption key"""
        # Generate new key
        fernet_key = KeyManagementService.generate_fernet_key()
        key_id = KeyManagementService.generate_key_id()
        
        # Get next version number
        last_key = db.query(EncryptionKey).order_by(EncryptionKey.key_version.desc()).first()
        next_version = (last_key.key_version + 1) if last_key else 1
        
        # Encrypt key with master key
        encrypted_key = KeyManagementService.encrypt_key_with_master(master_key, fernet_key)
        
        # Deprecate old active keys
        old_active_keys = db.query(EncryptionKey).filter(
            and_(
                EncryptionKey.is_active == True,
                EncryptionKey.is_deprecated == False
            )
        ).all()
        
        for old_key in old_active_keys:
            old_key.is_active = False
            old_key.is_deprecated = True
            old_key.deprecated_at = datetime.now(timezone.utc)
        
        # Create new key
        new_key = EncryptionKey(
            key_id=key_id,
            key_version=next_version,
            encrypted_key=encrypted_key,
            is_active=True,
            is_deprecated=False,
            created_by=created_by,
            description=description or f"Key version {next_version}"
        )
        
        db.add(new_key)
        db.commit()
        db.refresh(new_key)
        
        logger.info(f"Created new encryption key: {key_id}, version: {next_version}")
        
        return new_key
    
    @staticmethod
    def rotate_key(
        db: Session,
        master_key: bytes,
        created_by: Optional[int] = None,
        description: Optional[str] = None
    ) -> EncryptionKey:
        """Rotate encryption key (create new active key, deprecate old ones)"""
        return KeyManagementService.create_key(db, master_key, created_by, description)
    
    @staticmethod
    def get_key_for_encryption(db: Session, master_key: bytes) -> bytes:
        """Get active key for encryption (increments usage count)"""
        key_record = KeyManagementService.get_active_key(db, master_key)
        
        if not key_record:
            # No active key, create one
            logger.warning("No active encryption key found, creating new key")
            key_record = KeyManagementService.create_key(db, master_key)
        
        # Decrypt key
        fernet_key = KeyManagementService.decrypt_key_with_master(
            master_key,
            key_record.encrypted_key
        )
        
        # Increment usage count
        key_record.usage_count += 1
        key_record.last_used_at = datetime.now(timezone.utc)
        db.commit()
        
        return fernet_key
    
    @staticmethod
    def get_key_for_decryption(
        db: Session,
        master_key: bytes,
        key_version: Optional[int] = None
    ) -> Optional[bytes]:
        """Get key for decryption (tries active key first, then deprecated keys)"""
        if key_version:
            # Try specific version
            key_record = KeyManagementService.get_key_by_version(db, key_version)
            if key_record:
                fernet_key = KeyManagementService.decrypt_key_with_master(
                    master_key,
                    key_record.encrypted_key
                )
                return fernet_key
        
        # Try active key first
        key_record = KeyManagementService.get_active_key(db, master_key)
        if key_record:
            fernet_key = KeyManagementService.decrypt_key_with_master(
                master_key,
                key_record.encrypted_key
            )
            return fernet_key
        
        # Try deprecated keys (for backward compatibility)
        deprecated_keys = KeyManagementService.get_deprecated_keys(db)
        for key_record in deprecated_keys:
            try:
                fernet_key = KeyManagementService.decrypt_key_with_master(
                    master_key,
                    key_record.encrypted_key
                )
                return fernet_key
            except Exception as e:
                logger.warning(f"Failed to decrypt key {key_record.key_id}: {e}")
                continue
        
        return None
    
    @staticmethod
    def should_rotate_key(db: Session, rotation_interval_days: int = 90) -> bool:
        """Check if key should be rotated based on age"""
        active_key = db.query(EncryptionKey).filter(
            and_(
                EncryptionKey.is_active == True,
                EncryptionKey.is_deprecated == False
            )
        ).first()
        
        if not active_key:
            return True  # No active key, should create one
        
        age_days = (datetime.now(timezone.utc) - active_key.created_at).days
        return age_days >= rotation_interval_days
    
    @staticmethod
    def get_rotation_status(db: Session, rotation_interval_days: int = 90) -> Dict:
        """Get key rotation status information"""
        # Get active key without master key (we only need metadata, not decryption)
        active_key = db.query(EncryptionKey).filter(
            and_(
                EncryptionKey.is_active == True,
                EncryptionKey.is_deprecated == False
            )
        ).order_by(EncryptionKey.created_at.desc()).first()
        
        if not active_key:
            return {
                "has_active_key": False,
                "should_rotate": True,
                "days_until_rotation": 0,
                "key_age_days": 0
            }
        
        age_days = (datetime.now(timezone.utc) - active_key.created_at).days
        days_until_rotation = max(0, rotation_interval_days - age_days)
        
        return {
            "has_active_key": True,
            "should_rotate": age_days >= rotation_interval_days,
            "days_until_rotation": days_until_rotation,
            "key_age_days": age_days,
            "key_version": active_key.key_version,
            "key_id": active_key.key_id,
            "usage_count": active_key.usage_count
        }

