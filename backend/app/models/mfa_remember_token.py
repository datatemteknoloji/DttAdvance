"""
MFA Remember Token Model
Stores device remember tokens for MFA bypass within configured period
"""
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class MFARememberToken(Base):
    __tablename__ = "mfa_remember_tokens"
    
    id = Column(Integer, primary_key=True, index=True)
    ad_user_id = Column(
        Integer, 
        ForeignKey("ad_users.id", ondelete="CASCADE"), 
        nullable=True,  # Made nullable for local users
        index=True
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,  # For local users
        index=True
    )
    token_hash = Column(String(64), nullable=False)  # SHA-256 hash of token
    device_info = Column(String(500), nullable=True)  # Browser/device info (User-Agent)
    device_fingerprint = Column(String(64), nullable=True)  # SHA-256 hash of device fingerprint
    ip_address = Column(String(45), nullable=True)  # IPv4 or IPv6
    country = Column(String(100), nullable=True)  # Country name from GeoIP
    city = Column(String(100), nullable=True)  # City name from GeoIP
    country_code = Column(String(10), nullable=True)  # ISO country code (e.g., TR, US)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    
    # Relationships
    ad_user = relationship("ADUser", backref="mfa_remember_tokens")
    user = relationship("User", backref="mfa_remember_tokens")
    
    # Composite indexes for efficient lookup
    __table_args__ = (
        Index('ix_mfa_remember_tokens_ad_user_hash', 'ad_user_id', 'token_hash'),
        Index('ix_mfa_remember_tokens_user_hash', 'user_id', 'token_hash'),
    )
    
    def __repr__(self):
        return f"<MFARememberToken(ad_user_id={self.ad_user_id}, user_id={self.user_id}, ip_address={self.ip_address}, country={self.country}, expires_at={self.expires_at})>"

