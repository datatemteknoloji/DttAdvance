"""
Encryption Key Model
Key Management System için encryption key versioning
"""
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, Index
from sqlalchemy.sql import func
from app.core.database import Base


class EncryptionKey(Base):
    __tablename__ = "encryption_keys"
    
    id = Column(Integer, primary_key=True, index=True)
    key_id = Column(String(255), unique=True, nullable=False, index=True)  # Unique key identifier
    key_version = Column(Integer, nullable=False, default=1)  # Key version number
    encrypted_key = Column(Text, nullable=False)  # Encrypted key (base64 encoded Fernet key)
    is_active = Column(Boolean, default=True, nullable=False)  # Active key for encryption
    is_deprecated = Column(Boolean, default=False, nullable=False)  # Deprecated key (for decryption only)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deprecated_at = Column(DateTime(timezone=True), nullable=True)  # When key was deprecated
    created_by = Column(Integer, nullable=True)  # User ID who created the key
    description = Column(Text, nullable=True)  # Optional description
    usage_count = Column(Integer, default=0, nullable=False)  # Number of times key was used
    last_used_at = Column(DateTime(timezone=True), nullable=True)  # Last usage timestamp
    
    # Index for active keys
    __table_args__ = (
        Index('idx_encryption_keys_active', 'is_active', 'is_deprecated'),
    )
    
    def __repr__(self):
        return f"<EncryptionKey(key_id={self.key_id}, version={self.key_version}, active={self.is_active})>"


