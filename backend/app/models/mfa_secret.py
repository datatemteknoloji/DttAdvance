"""
MFA Secret Model
Stores TOTP secrets and backup codes for customer MFA
"""
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import ARRAY
from app.core.database import Base


class MFASecret(Base):
    __tablename__ = "mfa_secrets"
    
    id = Column(Integer, primary_key=True, index=True)
    ad_user_id = Column(
        Integer, 
        ForeignKey("ad_users.id", ondelete="CASCADE"), 
        nullable=True,  # Made nullable to support local users
        index=True
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,  # For local users
        index=True
    )
    secret = Column(String(32), nullable=False)  # TOTP base32 secret
    backup_codes = Column(ARRAY(String(64)))  # Hashed backup codes (SHA-256)
    enabled = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    last_verified_at = Column(DateTime(timezone=True), nullable=True)
    
    # Relationships
    ad_user = relationship("ADUser", backref="mfa_secret", uselist=False)
    user = relationship("User", backref="mfa_secret", uselist=False)
    
    # Note: Unique constraints are handled via partial indexes in migration
    # PostgreSQL allows NULL values in unique columns, so this works correctly
    
    def __repr__(self):
        return f"<MFASecret(ad_user_id={self.ad_user_id}, user_id={self.user_id}, enabled={self.enabled})>"

