"""
Encryption Key Repository
Database operations for encryption keys
"""
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy import and_
from app.models.encryption_key import EncryptionKey


class EncryptionKeyRepository:
    """Repository for encryption key operations"""
    
    @staticmethod
    def get_by_id(db: Session, key_id: int) -> Optional[EncryptionKey]:
        """Get encryption key by ID"""
        return db.query(EncryptionKey).filter(EncryptionKey.id == key_id).first()
    
    @staticmethod
    def get_by_key_id(db: Session, key_id: str) -> Optional[EncryptionKey]:
        """Get encryption key by key_id"""
        return db.query(EncryptionKey).filter(EncryptionKey.key_id == key_id).first()
    
    @staticmethod
    def get_active(db: Session) -> Optional[EncryptionKey]:
        """Get active encryption key"""
        return db.query(EncryptionKey).filter(
            and_(
                EncryptionKey.is_active == True,
                EncryptionKey.is_deprecated == False
            )
        ).order_by(EncryptionKey.created_at.desc()).first()
    
    @staticmethod
    def get_all(db: Session) -> List[EncryptionKey]:
        """Get all encryption keys"""
        return db.query(EncryptionKey).order_by(EncryptionKey.created_at.desc()).all()
    
    @staticmethod
    def get_deprecated(db: Session) -> List[EncryptionKey]:
        """Get all deprecated keys"""
        return db.query(EncryptionKey).filter(
            EncryptionKey.is_deprecated == True
        ).order_by(EncryptionKey.deprecated_at.desc()).all()
    
    @staticmethod
    def create(db: Session, key: EncryptionKey) -> EncryptionKey:
        """Create new encryption key"""
        db.add(key)
        db.commit()
        db.refresh(key)
        return key
    
    @staticmethod
    def update(db: Session, key: EncryptionKey) -> EncryptionKey:
        """Update encryption key"""
        db.commit()
        db.refresh(key)
        return key
    
    @staticmethod
    def delete(db: Session, key_id: int) -> bool:
        """Delete encryption key"""
        key = EncryptionKeyRepository.get_by_id(db, key_id)
        if key:
            db.delete(key)
            db.commit()
            return True
        return False


